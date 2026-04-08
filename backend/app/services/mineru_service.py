from __future__ import annotations

import logging
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import yaml

logger = logging.getLogger("mineru_service")


@dataclass(frozen=True)
class MinerUConfig:
    mode: str
    container_name: str
    command: List[str]
    output_ext: str
    allowed_suffix: List[str]
    timeout_seconds: int


@dataclass(frozen=True)
class MinerURunResult:
    stdout_tail: str
    stderr_tail: str


def _default_root() -> Path:
    env_root = os.getenv("NOTICE_EXTRACT_ROOT")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[3]


def _default_cfg_path() -> str:
    root = _default_root()
    candidates = [
        os.getenv("MINERU_CONFIG"),
        str(root / "configs" / "mineru.yaml"),
        "/app/configs/mineru.yaml",
        "configs/mineru.yaml",
    ]
    for p in candidates:
        if not p:
            continue
        if Path(p).exists():
            return p
    return str(root / "configs" / "mineru.yaml")


def _load_mineru_cfg() -> MinerUConfig:
    cfg_path = _default_cfg_path()
    with open(cfg_path, "r", encoding="utf-8") as f:
        y = yaml.safe_load(f)
    m = y["mineru"]
    return MinerUConfig(
        mode=m.get("mode", "local_subprocess"),
        container_name=m.get("container_name") or os.getenv("MINERU_CONTAINER_NAME", "notice-extract-mineru"),
        command=list(m.get("command", ["mineru", "convert"])),
        output_ext=m.get("output_ext", ".md"),
        allowed_suffix=list(m.get("allowed_suffix", [".pdf", ".docx", ".png", ".jpg", ".jpeg"])),
        timeout_seconds=int(m.get("timeout_seconds", 900)),
    )


def _clean_subprocess_env() -> dict[str, str]:
    """
    给 MinerU 一个干净环境，避免继承父进程里的代理污染。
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
    env["HF_HUB_OFFLINE"] = "0"
    env["TRANSFORMERS_OFFLINE"] = "0"
    env.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    # MinerU 混合模式显存压缩：1 是最低档
    env.setdefault("MINERU_HYBRID_BATCH_RATIO", "1")
    env.setdefault("NOTICE_EXTRACT_ROOT", str(root))

    return env


def _pick_output_md(output_dir: Path) -> Optional[Path]:
    md_like: list[Path] = []
    for p in output_dir.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() in {".md", ".markdown", ".mkd"}:
            md_like.append(p)
    if not md_like:
        return None
    md_like.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return md_like[0]


def _pick_recent_md_nearby(task_dir: Path, since_ts: float) -> Optional[Path]:
    md_like: list[Path] = []
    for p in task_dir.rglob("*"):
        if not p.is_file():
            continue
        if p.suffix.lower() not in {".md", ".markdown", ".mkd"}:
            continue
        try:
            if p.stat().st_mtime >= max(0.0, since_ts - 3.0):
                md_like.append(p)
        except Exception:
            continue
    if not md_like:
        return None
    md_like.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return md_like[0]


def _pick_recent_md_in_roots(
    *,
    roots: list[Path],
    since_ts: float,
    filename_hint: str,
) -> Optional[Path]:
    md_like: list[tuple[int, float, Path]] = []

    for root in roots:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() not in {".md", ".markdown", ".mkd"}:
                continue
            try:
                mtime = p.stat().st_mtime
            except Exception:
                continue
            if mtime < max(0.0, since_ts - 5.0):
                continue

            score = 0
            name_lower = p.name.lower()
            if filename_hint and filename_hint.lower() in name_lower:
                score += 2
            if "mineru" in str(p).lower():
                score += 1
            md_like.append((score, mtime, p))

    if not md_like:
        return None
    md_like.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return md_like[0][2]


def _list_tree_for_debug(base_dir: Path, limit: int = 80) -> str:
    rows: list[str] = []
    try:
        for idx, p in enumerate(sorted(base_dir.rglob("*"), key=lambda x: str(x))):
            if idx >= limit:
                rows.append("... (truncated)")
                break
            kind = "dir" if p.is_dir() else "file"
            rows.append(f"[{kind}] {p}")
    except Exception as e:
        rows.append(f"<list failed: {e}>")
    return "\n".join(rows)


def _build_cmd(cfg: MinerUConfig, input_path: Path, output_dir: Path) -> list[str]:
    cmd = list(cfg.command)
    if not cmd:
        cmd = ["mineru", "convert"]
    elif "convert" not in cmd:
        cmd.append("convert")
    return cmd + ["-p", str(input_path), "-o", str(output_dir)]


def _run_local(cfg: MinerUConfig, cmd: list[str]) -> MinerURunResult:
    logger.info("mineru local exec start | cmd=%s", " ".join(cmd))
    start = time.time()

    p = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="ignore",
        timeout=cfg.timeout_seconds,
        env=_clean_subprocess_env(),
    )

    dur = time.time() - start
    logger.info("mineru local exec end | exit_code=%s | seconds=%.2f", p.returncode, dur)

    out_tail = (p.stdout or "")[-2000:]
    err_tail = (p.stderr or "")[-4000:]

    if out_tail:
        logger.info("mineru local stdout tail:\n%s", out_tail)
    if err_tail:
        logger.info("mineru local stderr tail:\n%s", err_tail)

    if p.returncode != 0:
        tail = (p.stderr or p.stdout or "")[-4000:]
        raise RuntimeError(f"MinerU convert failed (exit_code={p.returncode}). tail:\n{tail}")

    return MinerURunResult(stdout_tail=out_tail, stderr_tail=err_tail)


def _run_docker(cfg: MinerUConfig, cmd: list[str]) -> MinerURunResult:
    import docker  # type: ignore

    client = docker.from_env()
    try:
        container = client.containers.get(cfg.container_name)
    except Exception as e:
        raise RuntimeError(f"MinerU container not found: {cfg.container_name}. error={e}") from e

    logger.info("mineru docker exec start | container=%s | cmd=%s", cfg.container_name, " ".join(cmd))
    start = time.time()
    exec_id = container.client.api.exec_create(container.id, cmd, stdout=True, stderr=True)
    out = container.client.api.exec_start(exec_id, stream=False, demux=False)
    resp = container.client.api.exec_inspect(exec_id)
    exit_code = resp.get("ExitCode", 1)
    dur = time.time() - start
    logger.info("mineru docker exec end | exit_code=%s | seconds=%.2f", exit_code, dur)

    if exit_code != 0:
        tail = out.decode("utf-8", errors="ignore")[-4000:] if isinstance(out, (bytes, bytearray)) else str(out)[-4000:]
        raise RuntimeError(f"MinerU convert failed (exit_code={exit_code}). tail:\n{tail}")

    out_text = out.decode("utf-8", errors="ignore") if isinstance(out, (bytes, bytearray)) else str(out)
    out_tail = out_text[-2000:]
    if out_tail:
        logger.info("mineru docker output tail:\n%s", out_tail)

    return MinerURunResult(stdout_tail=out_tail, stderr_tail="")


def convert_to_md(input_path: Path, output_dir: Path) -> Path:
    cfg = _load_mineru_cfg()
    started_at = time.time()

    if input_path.suffix.lower() not in [s.lower() for s in cfg.allowed_suffix]:
        raise ValueError(f"Unsupported file suffix: {input_path.name}")

    output_dir.mkdir(parents=True, exist_ok=True)
    cmd = _build_cmd(cfg, input_path, output_dir)

    if cfg.mode == "local_subprocess":
        run_result = _run_local(cfg, cmd)
    elif cfg.mode == "docker_exec":
        run_result = _run_docker(cfg, cmd)
    else:
        raise ValueError(f"Unsupported mineru mode: {cfg.mode}")

    md = _pick_output_md(output_dir)
    if not md:
        nearby = _pick_recent_md_nearby(output_dir.parent, started_at)
        if nearby:
            logger.warning(
                "mineru md not found under output_dir, but found nearby recent markdown | output_dir=%s | nearby=%s",
                output_dir,
                nearby,
            )
            md = nearby

    if not md:
        root = _default_root()
        recent_global = _pick_recent_md_in_roots(
            roots=[
                root / "data" / "tasks",
                root / "data" / "tmp",
                Path("/tmp"),
            ],
            since_ts=started_at,
            filename_hint=input_path.stem,
        )
        if recent_global:
            logger.warning(
                "mineru md not found in task dir, but found recent markdown in global roots | found=%s",
                recent_global,
            )
            md = recent_global

    if not md:
        debug_tree = _list_tree_for_debug(output_dir.parent)
        raise RuntimeError(
            f"MinerU finished but no markdown-like file found under: {output_dir}. "
            "Checked suffixes: .md/.markdown/.mkd\n"
            f"Task tree snapshot:\n{debug_tree}\n"
            f"MinerU stdout tail:\n{run_result.stdout_tail}\n"
            f"MinerU stderr tail:\n{run_result.stderr_tail}"
        )

    return md
