from __future__ import annotations

from pathlib import Path
import logging
import math
import time

from backend.app.core.paths import ensure_task_dirs
from backend.app.core.logging import get_task_logger
from backend.app.services.task_service import update_status
from backend.app.services.mineru_service import convert_to_md
from backend.app.services.preprocess_service import build_candidates
from backend.app.services.runtime_switcher import ensure_parse_mode
from backend.app.services.docx_to_pdf_service import docx_to_pdf

logger = logging.getLogger("parse_pipeline")


def _iter_raw_files(raw_dir: Path) -> list[Path]:
    files: list[Path] = []
    for p in raw_dir.rglob("*"):
        if p.is_file():
            files.append(p)
    files.sort(key=lambda x: str(x))  # 稳定排序，保证可复现
    return files


def _is_supported_input(p: Path) -> bool:
    suf = p.suffix.lower()
    # MinerU 支持：pdf/png/jpg/jpeg；docx 我们会先转 pdf
    return suf in {".pdf", ".png", ".jpg", ".jpeg", ".docx"}


def _safe_eta(elapsed_sec: float, finished_steps: int, total_steps: int) -> int | None:
    if finished_steps <= 0 or total_steps <= 0:
        return None
    avg = elapsed_sec / max(finished_steps, 1)
    remain = max(0, total_steps - finished_steps)
    return int(math.ceil(avg * remain))


def _push_progress(
    *,
    task_id: str,
    status: str,
    stage: str,
    current_stage: str,
    stage_text: str,
    progress: int,
    current_step: int,
    total_steps: int,
    started_at: float,
    current_file: str | None = None,
    message: str | None = None,
    extra: dict | None = None,
) -> None:
    elapsed = max(0.0, time.time() - started_at)
    eta_seconds = _safe_eta(elapsed, current_step, total_steps)

    detail = {
        "stage": stage,
        "current_stage": current_stage,
        "stage_text": stage_text,
        "progress": max(0, min(100, int(progress))),
        "current_step": int(current_step),
        "total_steps": int(total_steps),
        "elapsed_seconds": int(elapsed),
        "eta_seconds": eta_seconds,
        "current_file": current_file,
        "message": message or stage_text,
    }
    if extra:
        detail.update(extra)

    update_status(task_id, status, detail)


async def run_parse(task_id: str) -> None:
    """
    parse（Async）：
    - raw 下：pdf/png/jpg/jpeg/docx
    - docx：先转 pdf 到 raw/converted/
    - 统一交给 MinerU 解析（最终产出 parsed/<stem>.md）
    - build candidates + 更新任务状态（真实进度）
    """
    dirs = ensure_task_dirs(task_id)
    raw_dir = dirs["raw"]
    parsed_dir = dirs["parsed"]
    candidates_dir = dirs["candidates"]
    task_log = get_task_logger(dirs["logs"] / "parse.log")

    task_log.info(f"parse start | task_id={task_id} | raw_dir={raw_dir}")
    started_at = time.time()

    try:
        # 粗粒度总步骤：
        # 1 切换解析模式
        # 2 扫描文件
        # 3..N 每个文件处理
        # N+1 写 INDEX
        # N+2 build candidates
        # N+3 完成
        _push_progress(
            task_id=task_id,
            status="parsing",
            stage="parse",
            current_stage="prepare",
            stage_text="准备解析任务",
            progress=2,
            current_step=0,
            total_steps=1,
            started_at=started_at,
            message="正在准备任务目录与日志",
        )

        # 1) 自动切到解析模式：停 vllm、启 mineru
        await ensure_parse_mode()
        task_log.info("ensure_parse_mode ok")

        raw_files = [p for p in _iter_raw_files(raw_dir) if _is_supported_input(p)]
        if not raw_files:
            raise RuntimeError("No supported input files found in raw/ (pdf/png/jpg/jpeg/docx)")

        total_steps = len(raw_files) + 4
        # 已完成：切模式 + 扫描
        _push_progress(
            task_id=task_id,
            status="parsing",
            stage="parse",
            current_stage="scan_files",
            stage_text="扫描输入文件",
            progress=8,
            current_step=1,
            total_steps=total_steps,
            started_at=started_at,
            message=f"共发现 {len(raw_files)} 个待处理文件",
            extra={"file_count": len(raw_files)},
        )

        outputs: list[dict] = []
        converted_dir = raw_dir / "converted"
        converted_dir.mkdir(parents=True, exist_ok=True)

        # 2..文件处理
        for idx, f in enumerate(raw_files, start=1):
            if f.name.lower().endswith(".pkl"):
                continue

            current_step = 1 + idx
            base_progress = 8 + int((idx - 1) / max(len(raw_files), 1) * 72)

            _push_progress(
                task_id=task_id,
                status="parsing",
                stage="parse",
                current_stage="convert_file",
                stage_text="解析文件中",
                progress=base_progress,
                current_step=current_step,
                total_steps=total_steps,
                started_at=started_at,
                current_file=f.name,
                message=f"正在处理第 {idx}/{len(raw_files)} 个文件：{f.name}",
            )

            # 1) docx -> pdf
            src_for_mineru = f
            if f.suffix.lower() == ".docx":
                task_log.info(f"docx detected | file={f.name} | converting to pdf")
                _push_progress(
                    task_id=task_id,
                    status="parsing",
                    stage="parse",
                    current_stage="docx_to_pdf",
                    stage_text="DOCX 转 PDF",
                    progress=min(base_progress + 2, 86),
                    current_step=current_step,
                    total_steps=total_steps,
                    started_at=started_at,
                    current_file=f.name,
                    message=f"正在将 DOCX 转成 PDF：{f.name}",
                )
                src_for_mineru = docx_to_pdf(f, converted_dir)
                task_log.info(f"docx->pdf ok | docx={f.name} | pdf={src_for_mineru.name}")

            # 2) 输出 md 文件名：用“原始文件 stem”
            out_md_path = parsed_dir / f"{f.stem}.md"

            # 幂等：已存在就跳过
            if out_md_path.exists() and out_md_path.stat().st_size > 50:
                task_log.info(f"skip existing | file={f.name} | md={out_md_path.name}")
                outputs.append(
                    {
                        "input": str(f),
                        "source_for_mineru": str(src_for_mineru),
                        "md": str(out_md_path),
                        "mode": "skip",
                    }
                )
                continue

            task_log.info(f"convert start | file={f.name} | mineru_src={src_for_mineru.name}")

            _push_progress(
                task_id=task_id,
                status="parsing",
                stage="parse",
                current_stage="mineru_convert",
                stage_text="MinerU 解析中",
                progress=min(base_progress + 5, 88),
                current_step=current_step,
                total_steps=total_steps,
                started_at=started_at,
                current_file=f.name,
                message=f"正在调用 MinerU 解析：{src_for_mineru.name}",
            )

            # 3) MinerU -> md
            md_found = convert_to_md(src_for_mineru, parsed_dir)
            md_text = md_found.read_text(encoding="utf-8", errors="ignore")
            out_md_path.write_text(md_text, encoding="utf-8")

            task_log.info(f"convert ok | file={f.name} | md={out_md_path.name} | from={md_found}")
            outputs.append(
                {
                    "input": str(f),
                    "source_for_mineru": str(src_for_mineru),
                    "md": str(out_md_path),
                    "mode": "mineru",
                }
            )

        # 写 INDEX
        step_index = len(raw_files) + 2
        _push_progress(
            task_id=task_id,
            status="parsing",
            stage="parse",
            current_stage="write_index",
            stage_text="整理解析结果索引",
            progress=90,
            current_step=step_index,
            total_steps=total_steps,
            started_at=started_at,
            message="正在写入 INDEX.md",
        )

        index_md = parsed_dir / "INDEX.md"
        lines = ["# PARSED INDEX\n\n"]
        for o in outputs:
            lines.append(f"- input: {o['input']}\n")
            lines.append(f"  - mineru_src: {o['source_for_mineru']}\n")
            lines.append(f"  - md: {o['md']}\n")
            lines.append(f"  - mode: {o['mode']}\n")
        index_md.write_text("".join(lines), encoding="utf-8")

        # preprocess: build extract candidates
        step_candidates = len(raw_files) + 3
        _push_progress(
            task_id=task_id,
            status="parsing",
            stage="parse",
            current_stage="build_candidates",
            stage_text="构建候选片段",
            progress=95,
            current_step=step_candidates,
            total_steps=total_steps,
            started_at=started_at,
            message="正在生成 extract_candidates 与 evidence_map",
        )

        build_candidates(task_id, parsed_dir, candidates_dir, dirs["logs"])

        # done
        step_done = len(raw_files) + 4
        _push_progress(
            task_id=task_id,
            status="parsed",
            stage="parse",
            current_stage="done",
            stage_text="解析完成",
            progress=100,
            current_step=step_done,
            total_steps=total_steps,
            started_at=started_at,
            message=f"解析完成，共输出 {len(outputs)} 个文件",
            extra={
                "parsed_dir": str(parsed_dir),
                "outputs": outputs,
                "file_count": len(outputs),
            },
        )
        task_log.info(f"parse done | task_id={task_id} | parsed_dir={parsed_dir} | files={len(outputs)}")

    except Exception as e:
        update_status(
            task_id,
            "failed",
            {
                "stage": "parse",
                "current_stage": "failed",
                "stage_text": "解析失败",
                "progress": 0,
                "error": str(e),
                "elapsed_seconds": int(max(0.0, time.time() - started_at)),
            },
        )
        task_log.exception(f"parse failed | task_id={task_id} | err={e}")
        raise