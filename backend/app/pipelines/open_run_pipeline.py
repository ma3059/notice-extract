"""
Open API 专用流水线：合并解析（仅附件文件）+ 抽取，一次调用完成。
公告已在上传阶段转为 parsed/notice.md，无需 MinerU 解析。
"""
from __future__ import annotations

import logging
import math
import time
from pathlib import Path

from backend.app.core.logging import get_task_logger
from backend.app.core.paths import ensure_task_dirs
from backend.app.pipelines.extract_pipeline import run_extract
from backend.app.services.docx_to_pdf_service import docx_to_pdf
from backend.app.services.mineru_service import convert_to_md
from backend.app.services.preprocess_service import build_candidates
from backend.app.services.runtime_switcher import ensure_extract_mode, ensure_parse_mode
from backend.app.services.task_service import update_status

logger = logging.getLogger("open_run_pipeline")

_SUPPORTED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".docx"}


def _iter_attachment_files(raw_dir: Path) -> list[Path]:
    """只扫描 raw/attachments/ 下的支持格式文件。"""
    att_dir = raw_dir / "attachments"
    if not att_dir.exists():
        return []
    files = [p for p in att_dir.rglob("*") if p.is_file() and p.suffix.lower() in _SUPPORTED_SUFFIXES]
    files.sort(key=lambda x: str(x))
    return files


def _safe_eta(elapsed_sec: float, finished: int, total: int) -> int | None:
    if finished <= 0 or total <= 0:
        return None
    avg = elapsed_sec / max(finished, 1)
    remain = max(0, total - finished)
    return int(math.ceil(avg * remain))


def _push(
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
    message: str | None = None,
    extra: dict | None = None,
) -> None:
    elapsed = max(0.0, time.time() - started_at)
    detail: dict = {
        "stage": stage,
        "current_stage": current_stage,
        "stage_text": stage_text,
        "progress": max(0, min(100, int(progress))),
        "current_step": int(current_step),
        "total_steps": int(total_steps),
        "elapsed_seconds": int(elapsed),
        "eta_seconds": _safe_eta(elapsed, current_step, total_steps),
        "message": message or stage_text,
    }
    if extra:
        detail.update(extra)
    update_status(task_id, status, detail)


async def run_open(task_id: str, force: bool = False) -> None:
    """
    Open API 一体化流水线：
    1. 解析附件（MinerU）→ parsed/<stem>.md
    2. build_candidates（公告 notice.md + 附件 md 合并候选）
    3. run_extract（LLM 抽取）
    公告的 parsed/notice.md 已提前写好，跳过 MinerU 步骤。
    """
    dirs = ensure_task_dirs(task_id)
    raw_dir = dirs["raw"]
    parsed_dir = dirs["parsed"]
    candidates_dir = dirs["candidates"]
    task_log = get_task_logger(dirs["logs"] / "open_run.log")

    task_log.info(f"open_run start | task_id={task_id}")
    started_at = time.time()

    try:
        att_files = _iter_attachment_files(raw_dir)
        # 总步骤：切模式 + 每个附件 + 写 INDEX + build_candidates + 切抽取模式 + run_extract + done
        total_steps = len(att_files) + 6

        _push(
            task_id=task_id,
            status="parsing",
            stage="open_run",
            current_stage="prepare",
            stage_text="准备处理任务",
            progress=2,
            current_step=0,
            total_steps=total_steps,
            started_at=started_at,
            message="正在准备任务环境",
        )

        # ---------- 阶段一：解析附件（如果有附件才切解析模式）----------
        outputs: list[dict] = []

        if att_files:
            await ensure_parse_mode()
            task_log.info(f"ensure_parse_mode ok | attachments={len(att_files)}")

            converted_dir = raw_dir / "converted"
            converted_dir.mkdir(parents=True, exist_ok=True)

            for idx, f in enumerate(att_files, start=1):
                current_step = idx
                base_progress = 5 + int((idx - 1) / max(len(att_files), 1) * 40)

                _push(
                    task_id=task_id,
                    status="parsing",
                    stage="open_run",
                    current_stage="parse_attachment",
                    stage_text="解析附件中",
                    progress=base_progress,
                    current_step=current_step,
                    total_steps=total_steps,
                    started_at=started_at,
                    message=f"正在解析附件 {idx}/{len(att_files)}: {f.name}",
                )

                out_md_path = parsed_dir / f"{f.stem}.md"
                if out_md_path.exists() and out_md_path.stat().st_size > 50:
                    task_log.info(f"skip existing attachment md | file={f.name}")
                    outputs.append({"input": str(f), "md": str(out_md_path), "mode": "skip"})
                    continue

                src_for_mineru = f
                if f.suffix.lower() == ".docx":
                    task_log.info(f"docx->pdf | file={f.name}")
                    src_for_mineru = docx_to_pdf(f, converted_dir)

                md_found = convert_to_md(src_for_mineru, parsed_dir)
                md_text = md_found.read_text(encoding="utf-8", errors="ignore")
                out_md_path.write_text(md_text, encoding="utf-8")

                task_log.info(f"attachment parsed | file={f.name} | md={out_md_path.name}")
                outputs.append({"input": str(f), "md": str(out_md_path), "mode": "mineru"})

        else:
            task_log.info("no attachments, skipping parse mode switch")

        # ---------- 阶段二：写 INDEX ----------
        step_index = len(att_files) + 1
        _push(
            task_id=task_id,
            status="parsing",
            stage="open_run",
            current_stage="write_index",
            stage_text="整理解析结果",
            progress=50,
            current_step=step_index,
            total_steps=total_steps,
            started_at=started_at,
            message="正在写入 INDEX.md",
        )

        index_md = parsed_dir / "INDEX.md"
        lines = ["# PARSED INDEX\n\n"]
        # 把公告 notice.md 也记录进去
        notice_md = parsed_dir / "notice.md"
        if notice_md.exists():
            lines.append(f"- input: notice (html)\n")
            lines.append(f"  - md: {notice_md}\n")
            lines.append(f"  - mode: html_converted\n")
        for o in outputs:
            lines.append(f"- input: {o['input']}\n")
            lines.append(f"  - md: {o['md']}\n")
            lines.append(f"  - mode: {o['mode']}\n")
        index_md.write_text("".join(lines), encoding="utf-8")

        # ---------- 阶段三：build_candidates ----------
        step_cand = len(att_files) + 2
        _push(
            task_id=task_id,
            status="parsing",
            stage="open_run",
            current_stage="build_candidates",
            stage_text="构建候选片段",
            progress=56,
            current_step=step_cand,
            total_steps=total_steps,
            started_at=started_at,
            message="正在生成 extract_candidates 与 evidence_map",
        )

        build_candidates(task_id, parsed_dir, candidates_dir, dirs["logs"])
        task_log.info("build_candidates ok")

        # 确认 notice.md 存在；若无公告且无附件则直接报错
        if not notice_md.exists() and not outputs:
            raise RuntimeError("没有公告文本也没有附件，无法进行抽取")

        # ---------- 阶段四：切换到抽取模式 ----------
        step_switch = len(att_files) + 3
        _push(
            task_id=task_id,
            status="parsed",
            stage="open_run",
            current_stage="switch_extract_mode",
            stage_text="切换到抽取模式",
            progress=62,
            current_step=step_switch,
            total_steps=total_steps,
            started_at=started_at,
            message="正在切换到 LLM 抽取模式",
        )

        await ensure_extract_mode()
        task_log.info("ensure_extract_mode ok")

        # ---------- 阶段五：run_extract ----------
        step_extract = len(att_files) + 4
        _push(
            task_id=task_id,
            status="extracting",
            stage="open_run",
            current_stage="extracting",
            stage_text="LLM 抽取中",
            progress=65,
            current_step=step_extract,
            total_steps=total_steps,
            started_at=started_at,
            message="正在调用大模型抽取结构化数据",
        )

        items = await run_extract(task_id, force=force)
        task_log.info(f"open_run done | task_id={task_id} | items={len(items)}")

    except Exception as e:
        update_status(
            task_id,
            "failed",
            {
                "stage": "open_run",
                "current_stage": "failed",
                "stage_text": "处理失败",
                "progress": 0,
                "error": str(e),
                "elapsed_seconds": int(max(0.0, time.time() - started_at)),
            },
        )
        task_log.exception(f"open_run failed | task_id={task_id} | err={e}")
        raise
