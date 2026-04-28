from __future__ import annotations

import json
import logging
import math
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.app.core.config import settings
from backend.app.core.logging import get_task_logger
from backend.app.core.paths import ensure_task_dirs
from backend.app.schemas.items import ItemSchema
from backend.app.services.evidence_service import attach_evidence_to_items
from backend.app.services.llm_service import chat_extract_items
from backend.app.services.postcheck_service import (
    check_amount,
    postprocess_items,
    assign_package_total_middle_row_only,
)
from backend.app.services.preprocess_service import _count_table_rows_in_candidates
from backend.app.services.runtime_switcher import ensure_extract_mode
from backend.app.services.task_service import update_status

logger = logging.getLogger("extract_pipeline")


def _load_text(p: Path) -> str:
    if not p.exists():
        raise FileNotFoundError(f"File not found: {p}")
    return p.read_text(encoding="utf-8", errors="ignore").strip()


_TYPE_ALLOWED = {"直采", "维保"}
_QUALITY_ALLOWED = {"国产", "进口"}


def _infer_type(text: str) -> str:
    if not text:
        return "直采"
    kws = [
        "维保", "维护", "保养", "运维", "维修", "修理",
        "售后服务", "维保服务", "维保费", "保修服务", "技术支持服务", "服务费",
    ]
    for k in kws:
        if k in text:
            return "维保"
    return "直采"


def _infer_quality(text: str) -> str | None:
    if not text:
        return None
    t = text.lower()

    if "国产" in text or "国内" in text or "中国制造" in text or "made in china" in t:
        return "国产"
    if "进口" in text or "原装进口" in text or "进口品牌" in text:
        return "进口"

    m = re.search(r"made\s+in\s+([a-zA-Z ]+)", t)
    if m and "china" not in m.group(1):
        return "进口"

    return None


def _sanitize_type_quality(item: dict, context_text: str) -> None:
    v = item.get("类型")
    if v not in _TYPE_ALLOWED:
        item["类型"] = _infer_type(context_text)

    if "质量层次" not in item:
        item["质量层次"] = _infer_quality(context_text)
        return

    q = item.get("质量层次")
    if q is None:
        return
    if q not in _QUALITY_ALLOWED:
        item["质量层次"] = _infer_quality(context_text)


def _load_grouping_config(candidates_dir: Path) -> Optional[Dict[str, Any]]:
    cfg = candidates_dir / "candidates_sources.json"
    if not cfg.exists():
        return None
    try:
        obj = json.loads(cfg.read_text(encoding="utf-8"))
        if isinstance(obj, dict) and isinstance(obj.get("sources"), list) and obj["sources"]:
            return obj
    except Exception:
        return None
    return None


def _safe_eta(elapsed_sec: float, finished_steps: int, total_steps: int) -> int | None:
    if finished_steps <= 0 or total_steps <= 0:
        return None
    avg = elapsed_sec / max(finished_steps, 1)
    remain = max(0, total_steps - finished_steps)
    return int(math.ceil(avg * remain))


def _should_fail_on_under_extraction(expected_rows: int, actual_items: int) -> bool:
    """
    判定是否疑似“输出被截断/严重漏抽”，应直接失败。

    规则（保守）：
    - expected_rows < 2: 不判失败（避免误伤非表格）
    - expected_rows >= 2 且 actual_items == 0: 失败
    - expected_rows >= 8 且 actual_items <= 1: 失败（典型只落1条）
    - actual_items / expected_rows < 0.4: 失败
    """
    if expected_rows < 2:
        return False
    if actual_items <= 0:
        return True
    if expected_rows >= 8 and actual_items <= 1:
        return True
    ratio = actual_items / max(expected_rows, 1)
    return ratio < 0.4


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
    current_group: str | None = None,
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
        "current_group": current_group,
        "current_file": current_file,
        "message": message or stage_text,
    }
    if extra:
        detail.update(extra)

    update_status(task_id, status, detail)


async def _extract_one_group(
    *,
    group_source: str,
    candidates_text: str,
    candidates_md_path: Path,
    evidence_map_path: Path,
    dirs: Dict[str, Path],
    prompts_dir: Path,
    task_log,
) -> List[Dict[str, Any]]:
    expected_rows = _count_table_rows_in_candidates(candidates_md_path)

    obj = await chat_extract_items(
        candidates_text=candidates_text,
        prompts_dir=prompts_dir,
        task_log=task_log,
        retries=1,
        allow_empty_items=(expected_rows < 2),
    )
    raw_items = obj.get("items", [])
    if not isinstance(raw_items, list):
        raw_items = []

    # 检测表格行数与抽取结果不一致
    actual_items = len(raw_items)
    if expected_rows > 0 and actual_items < expected_rows:
        task_log.warning(
            f"table row mismatch | group={group_source} | expected={expected_rows} | "
            f"actual={actual_items} | possible under-extraction"
        )

    if _should_fail_on_under_extraction(expected_rows, actual_items):
        raise RuntimeError(
            f"under-extraction detected (group={group_source}): expected_rows={expected_rows}, actual_items={actual_items}"
        )

    raw_items = postprocess_items(raw_items, parsed_dir=dirs["parsed"], allowed_sources=[group_source])

    raw_items = attach_evidence_to_items(
        items=raw_items,
        candidates_md_path=candidates_md_path,
        evidence_map_path=evidence_map_path,
        parsed_dir=dirs["parsed"],
    )

    for it in raw_items:
        if isinstance(it, dict):
            it["source_doc"] = group_source

    return raw_items


async def run_extract(task_id: str, force: bool = False) -> list[ItemSchema]:
    dirs = ensure_task_dirs(task_id)
    task_log = get_task_logger(dirs["logs"] / "extract.log")
    task_log.info(f"extract start | task_id={task_id}")
    started_at = time.time()

    result_dir = dirs["result"]
    items_path = result_dir / "items.json"
    resp_path = result_dir / "response.json"
    checks_path = result_dir / "checks.json"

    try:
        _push_progress(
            task_id=task_id,
            status="extracting",
            stage="extract",
            current_stage="prepare",
            stage_text="准备抽取任务",
            progress=2,
            current_step=0,
            total_steps=1,
            started_at=started_at,
            message="正在准备抽取环境",
        )

        await ensure_extract_mode()
        task_log.info("ensure_extract_mode ok")

        if not force and items_path.exists() and items_path.stat().st_size > 50:
            task_log.info("extract reuse existing result")
            data = json.loads(items_path.read_text(encoding="utf-8"))
            items = [ItemSchema(**x) for x in data.get("items", [])]

            _push_progress(
                task_id=task_id,
                status="extracted",
                stage="extract",
                current_stage="done",
                stage_text="抽取完成",
                progress=100,
                current_step=1,
                total_steps=1,
                started_at=started_at,
                message="复用已有抽取结果",
                extra={"result_dir": str(result_dir), "items": len(items)},
            )
            return items

        prompts_dir = Path(settings.paths.prompts_dir)

        candidates_dir = dirs["candidates"]
        grouping = _load_grouping_config(candidates_dir)

        raw_items_all: List[Dict[str, Any]] = []
        context_all_parts: List[str] = []

        group_count = 1 if not grouping else len(grouping.get("sources", []))
        total_steps = max(5, group_count + 4)

        _push_progress(
            task_id=task_id,
            status="extracting",
            stage="extract",
            current_stage="load_candidates",
            stage_text="读取候选片段",
            progress=8,
            current_step=1,
            total_steps=total_steps,
            started_at=started_at,
            message="正在读取 candidates 与 evidence map",
            extra={"group_count": group_count},
        )

        if not grouping:
            candidates_md = candidates_dir / "extract_candidates.md"
            candidates_text = _load_text(candidates_md)
            if len(candidates_text) < 20:
                raise RuntimeError("extract_candidates.md is too short; preprocess may have failed")

            step_no = 2
            _push_progress(
                task_id=task_id,
                status="extracting",
                stage="extract",
                current_stage="llm_extract",
                stage_text="模型抽取中",
                progress=35,
                current_step=step_no,
                total_steps=total_steps,
                started_at=started_at,
                current_group="single",
                current_file=candidates_md.name,
                message="正在调用大模型抽取单来源候选片段",
            )

            expected_rows = _count_table_rows_in_candidates(candidates_md)

            obj = await chat_extract_items(
                candidates_text=candidates_text,
                prompts_dir=prompts_dir,
                task_log=task_log,
                retries=1,
                allow_empty_items=(expected_rows < 2),
            )
            raw_items = obj.get("items", [])
            if not isinstance(raw_items, list):
                raw_items = []

            # 检测表格行数与抽取结果不一致
            actual_items = len(raw_items)
            if expected_rows > 0 and actual_items < expected_rows:
                task_log.warning(
                    f"table row mismatch | expected={expected_rows} | actual={actual_items} | "
                    f"candidates={candidates_md.name} | possible under-extraction"
                )

            if _should_fail_on_under_extraction(expected_rows, actual_items):
                raise RuntimeError(
                    f"under-extraction detected: expected_rows={expected_rows}, actual_items={actual_items}, "
                    f"candidates={candidates_md.name}"
                )

            _push_progress(
                task_id=task_id,
                status="extracting",
                stage="extract",
                current_stage="postprocess_single",
                stage_text="单来源后处理",
                progress=55,
                current_step=step_no,
                total_steps=total_steps,
                started_at=started_at,
                current_group="single",
                current_file=candidates_md.name,
                message="正在执行后处理与证据挂载",
            )

            raw_items = postprocess_items(raw_items, parsed_dir=dirs["parsed"], allowed_sources=None)

            raw_items = attach_evidence_to_items(
                items=raw_items,
                candidates_md_path=candidates_md,
                evidence_map_path=candidates_dir / "evidence_map.json",
                parsed_dir=dirs["parsed"],
            )

            for it in raw_items:
                if isinstance(it, dict) and "source_doc" not in it:
                    it["source_doc"] = ""

            raw_items_all.extend([x for x in raw_items if isinstance(x, dict)])
            context_all_parts.append(candidates_text)

        else:
            sources = grouping.get("sources", [])
            task_log.info(f"grouped extract enabled | groups={len(sources)}")

            for idx, g in enumerate(sources, start=1):
                src = g.get("source")
                cand_name = g.get("candidates_md")
                map_name = g.get("evidence_map")
                if not src or not cand_name or not map_name:
                    continue

                candidates_md_path = candidates_dir / cand_name
                evidence_map_path = candidates_dir / map_name

                if not candidates_md_path.exists() or not evidence_map_path.exists():
                    continue

                candidates_text = _load_text(candidates_md_path)
                if len(candidates_text) < 20:
                    task_log.warning(f"group candidates too short, skip | source={src} | file={cand_name}")
                    continue

                step_no = 1 + idx
                group_progress = 12 + int(idx / max(len(sources), 1) * 58)

                _push_progress(
                    task_id=task_id,
                    status="extracting",
                    stage="extract",
                    current_stage="group_extract",
                    stage_text="分组抽取中",
                    progress=max(18, group_progress - 10),
                    current_step=step_no,
                    total_steps=total_steps,
                    started_at=started_at,
                    current_group=src,
                    current_file=cand_name,
                    message=f"正在抽取第 {idx}/{len(sources)} 组：{src}",
                )

                group_items = await _extract_one_group(
                    group_source=src,
                    candidates_text=candidates_text,
                    candidates_md_path=candidates_md_path,
                    evidence_map_path=evidence_map_path,
                    dirs=dirs,
                    prompts_dir=prompts_dir,
                    task_log=task_log,
                )

                raw_items_all.extend([x for x in group_items if isinstance(x, dict)])
                context_all_parts.append(candidates_text)

        step_post = group_count + 2
        _push_progress(
            task_id=task_id,
            status="extracting",
            stage="extract",
            current_stage="postcheck",
            stage_text="后处理与金额校验",
            progress=82,
            current_step=step_post,
            total_steps=total_steps,
            started_at=started_at,
            message="正在规整字段并做金额校验",
        )

        context_text_all = "\n\n".join(context_all_parts)

        # 总包价写入每一行，便于前端逐行写表
        raw_items_all = assign_package_total_middle_row_only(raw_items_all)

        items: list[ItemSchema] = []
        all_checks = []

        for it in raw_items_all:
            if not isinstance(it, dict):
                continue

            _sanitize_type_quality(it, context_text_all)

            checks = check_amount(it)
            it["checks"] = checks
            all_checks.append({"item": it, "checks": checks})
            items.append(ItemSchema(**it))

        step_write = group_count + 3
        _push_progress(
            task_id=task_id,
            status="extracting",
            stage="extract",
            current_stage="write_result",
            stage_text="写入抽取结果",
            progress=93,
            current_step=step_write,
            total_steps=total_steps,
            started_at=started_at,
            message="正在写入 items.json / checks.json / response.json",
        )

        out_items = {"task_id": task_id, "items": [i.model_dump() for i in items]}
        items_path.write_text(json.dumps(out_items, ensure_ascii=False, indent=2), encoding="utf-8")

        checks_path.write_text(
            json.dumps({"task_id": task_id, "checks": all_checks}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        response = {"task_id": task_id, "status": "extracted", "items": [i.model_dump() for i in items]}
        resp_path.write_text(json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8")

        step_done = group_count + 4
        _push_progress(
            task_id=task_id,
            status="extracted",
            stage="extract",
            current_stage="done",
            stage_text="抽取完成",
            progress=100,
            current_step=step_done,
            total_steps=total_steps,
            started_at=started_at,
            message=f"抽取完成，共生成 {len(items)} 条结果",
            extra={"result_dir": str(result_dir), "items": len(items)},
        )
        task_log.info(f"extract done | task_id={task_id} | items={len(items)}")
        return items

    except Exception as e:
        update_status(
            task_id,
            "failed",
            {
                "stage": "extract",
                "current_stage": "failed",
                "stage_text": "抽取失败",
                "progress": 0,
                "error": str(e),
                "elapsed_seconds": int(max(0.0, time.time() - started_at)),
            },
        )
        task_log.exception(f"extract failed | task_id={task_id} | err={e}")
        raise
    