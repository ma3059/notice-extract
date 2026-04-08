from __future__ import annotations

import asyncio
import logging
import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx
import yaml

log = logging.getLogger("runtime_switcher")

_GPU_LOCK = asyncio.Lock()


def _default_root() -> Path:
    env_root = os.getenv("NOTICE_EXTRACT_ROOT")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[3]


def _clean_subprocess_env() -> dict[str, str]:
    """
    给 vLLM / 其他子进程一个“干净环境”：
    - 去掉代理变量，避免继承旧 shell 的脏代理
    - 固定 HF 缓存目录
    - 默认启用离线模式
    """
    root = _default_root()
    env = os.environ.copy()

    for k in [
        "http_proxy",
        "https_proxy",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "all_proxy",
        "ALL_PROXY",
    ]:
        env.pop(k, None)

    env.setdefault("no_proxy", "127.0.0.1,localhost,118.31.111.71")
    env.setdefault("HF_HOME", str(root / "data" / ".cache" / "huggingface"))
    env.setdefault("HUGGINGFACE_HUB_CACHE", str(root / "data" / ".cache" / "huggingface" / "hub"))
    env.setdefault("HF_HUB_OFFLINE", "1")
    env.setdefault("TRANSFORMERS_OFFLINE", "1")
    env.setdefault("NOTICE_EXTRACT_ROOT", str(root))

    return env


@dataclass(frozen=True)
class VLLMLaunchConfig:
    enabled: bool
    command: list[str]
    model_path: str
    served_model_name: str
    host: str
    port: int
    max_model_len: int
    gpu_memory_utilization: float
    tensor_parallel_size: int
    extra_args: list[str]


@dataclass(frozen=True)
class RuntimeConfig:
    base_url: str
    strategy: str
    pid_file: str
    log_file: str
    wait_ready_seconds: int
    poll_interval_seconds: float
    launch: VLLMLaunchConfig


def _models_cfg_path() -> str:
    root = _default_root()
    candidates = [
        os.getenv("MODELS_CONFIG"),
        str(root / "configs" / "models.yaml"),
        "/app/configs/models.yaml",
        "configs/models.yaml",
    ]
    for p in candidates:
        if not p:
            continue
        if Path(p).exists():
            return p
    return str(root / "configs" / "models.yaml")


def _load_runtime_cfg() -> RuntimeConfig:
    root = _default_root()
    cfg_path = _models_cfg_path()
    with open(cfg_path, "r", encoding="utf-8") as f:
        y = yaml.safe_load(f)

    v = y.get("vllm", {})
    runtime = v.get("runtime", {})
    launch = runtime.get("launch", {})

    base_url = os.getenv("VLLM_BASE_URL", str(v.get("base_url", "http://127.0.0.1:8000/v1"))).rstrip("/")
    pid_file = str(runtime.get("pid_file", str(root / "data" / "tmp" / "vllm.pid")))
    log_file = str(runtime.get("log_file", str(root / "data" / "tmp" / "vllm-runtime.log")))

    return RuntimeConfig(
        base_url=base_url,
        strategy=str(runtime.get("strategy", "keep_vllm_running")),
        pid_file=pid_file,
        log_file=log_file,
        wait_ready_seconds=int(runtime.get("wait_ready_seconds", 240)),
        poll_interval_seconds=float(runtime.get("poll_interval_seconds", 2.0)),
        launch=VLLMLaunchConfig(
            enabled=bool(launch.get("enabled", True)),
            command=list(launch.get("command", ["vllm", "serve"])),
            model_path=str(launch.get("model_path", str(root / "models" / "Qwen3-8B"))),
            served_model_name=str(launch.get("served_model_name", v.get("model", "extractor"))),
            host=str(launch.get("host", "127.0.0.1")),
            port=int(launch.get("port", 8000)),
            max_model_len=int(launch.get("max_model_len", 3172)),
            gpu_memory_utilization=float(launch.get("gpu_memory_utilization", 0.8)),
            tensor_parallel_size=int(launch.get("tensor_parallel_size", 1)),
            extra_args=[str(x) for x in launch.get("extra_args", [])],
        ),
    )


def _pid_from_file(pid_file: str) -> Optional[int]:
    p = Path(pid_file)
    if not p.exists():
        return None
    try:
        return int(p.read_text(encoding="utf-8").strip())
    except Exception:
        return None


def _is_pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _write_pid(pid_file: str, pid: int) -> None:
    p = Path(pid_file)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(pid), encoding="utf-8")


def _clear_pid(pid_file: str) -> None:
    p = Path(pid_file)
    if p.exists():
        p.unlink(missing_ok=True)


def _terminate_pid(pid: int, timeout_seconds: int = 30) -> None:
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if not _is_pid_alive(pid):
            return
        time.sleep(0.2)

    try:
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    except ProcessLookupError:
        pass


def _stop_vllm_process(cfg: RuntimeConfig) -> None:
    pid = _pid_from_file(cfg.pid_file)
    if not pid:
        return

    if not _is_pid_alive(pid):
        _clear_pid(cfg.pid_file)
        return

    log.info("switch->parse | stopping vllm process pid=%s", pid)
    try:
        _terminate_pid(pid)
    finally:
        _clear_pid(cfg.pid_file)


def _build_vllm_cmd(cfg: RuntimeConfig) -> list[str]:
    launch = cfg.launch
    cmd = list(launch.command)
    if not cmd:
        cmd = ["vllm", "serve"]

    cmd.extend(
        [
            launch.model_path,
            "--served-model-name",
            launch.served_model_name,
            "--host",
            launch.host,
            "--port",
            str(launch.port),
            "--max-model-len",
            str(launch.max_model_len),
            "--gpu-memory-utilization",
            str(launch.gpu_memory_utilization),
            "--tensor-parallel-size",
            str(launch.tensor_parallel_size),
        ]
    )
    if launch.extra_args:
        cmd.extend(launch.extra_args)
    return cmd


def _start_vllm_process(cfg: RuntimeConfig) -> None:
    if not cfg.launch.enabled:
        raise RuntimeError("vLLM launch is disabled in models.yaml runtime.launch.enabled")

    model_path = Path(cfg.launch.model_path)
    if not model_path.exists():
        raise RuntimeError(f"vLLM model path not found: {model_path}")

    pid = _pid_from_file(cfg.pid_file)
    if pid and _is_pid_alive(pid):
        return

    _clear_pid(cfg.pid_file)

    cmd = _build_vllm_cmd(cfg)
    log_path = Path(cfg.log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    log.info("switch->extract | starting vllm process | cmd=%s", " ".join(cmd))
    with open(log_path, "a", encoding="utf-8") as log_fp:
        proc = subprocess.Popen(
            cmd,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
            env=_clean_subprocess_env(),
        )
        _write_pid(cfg.pid_file, proc.pid)


async def _is_vllm_ready(base_url: str, timeout_seconds: int = 3) -> bool:
    url = base_url.rstrip("/") + "/models"
    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            r = await client.get(url)
            return r.status_code == 200
    except Exception:
        return False


async def _wait_vllm_ready(cfg: RuntimeConfig) -> None:
    deadline = time.time() + max(cfg.wait_ready_seconds, 1)
    while time.time() < deadline:
        if await _is_vllm_ready(cfg.base_url):
            log.info("vllm ready")
            return
        await asyncio.sleep(max(cfg.poll_interval_seconds, 0.1))
    raise RuntimeError("vLLM not ready after waiting")


async def ensure_parse_mode() -> None:
    async with _GPU_LOCK:
        cfg = _load_runtime_cfg()
        strategy = cfg.strategy.strip().lower()

        if strategy in {"pause_vllm_for_parse", "stop_vllm_for_parse", "strategy_b"}:
            _stop_vllm_process(cfg)
        else:
            log.info("switch->parse | strategy keeps vllm running: %s", cfg.strategy)


async def ensure_extract_mode() -> None:
    async with _GPU_LOCK:
        cfg = _load_runtime_cfg()

        if not await _is_vllm_ready(cfg.base_url):
            _start_vllm_process(cfg)

        await _wait_vllm_ready(cfg)