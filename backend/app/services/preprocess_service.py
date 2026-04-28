from __future__ import annotations

import re
import json
import hashlib
import logging
from pathlib import Path
from typing import List, Dict, Any, Sequence

from backend.app.core.logging import get_task_logger

logger = logging.getLogger("preprocess_service")

# ✅ 标题命中：向下取一段
TITLE_PATTERNS = [
    r"主要标的",
    r"货物清单",
    r"采购内容",
    r"合同标的",
    r"报价明细",
    r"成交信息",
    r"中标信息",
    r"成交供应商",
    r"中标（成交）供应商",
    r"供应商信息",
]

# 摘要字段标题 —— 这些块在排序时降低优先级，避免干扰表格抽取
SUMMARY_TITLE_PATTERNS = [
    r"主要标的名称",
    r"主要标的数量",
    r"主要标的单价",
    r"合同主要信息",
]

# ✅ 关键词命中：用于抓“成交供应商/人民币/质保/包总价”等散落段落
KEYWORDS = [
    # 类型/质量层次
    "类型", "直采", "维保",
    "质量层次", "国产", "进口", "国", "进", "无",

    # 明细字段
    "品种", "名称", "规格", "规格型号", "型号", "参数",
    "计量单位", "单位",
    "数量", "单价", "中标价", "成交价", "报价", "总价", "总金额", "金额", "合计",
    "包总价", "包价", "包干价", "总包价", "最高限价", "预算金额",

    # 供应商/中标主体
    "成交供应商", "成交供应商名称", "中标供应商", "中标单位", "成交单位",
    "中标", "成交", "供应商", "供应商名称",

    # 厂家/品牌
    "生产厂家", "厂家", "制造商", "品牌",

    # 币种
    "货币", "币种", "人民币", "CNY", "USD", "元", "万元", "¥", "$",

    # 质保/履约
    "质保", "质保期", "保修", "保修期", "服务期", "履约期限",
]

MD_TABLE_LINE_RE = re.compile(r"^\s*\|.*\|\s*$")
HTML_TABLE_START_RE = re.compile(r"<table\b", re.I)
HTML_TABLE_END_RE = re.compile(r"</table>", re.I)


def _is_title_line(line: str) -> bool:
    s = line.strip()
    return any(re.search(p, s) for p in TITLE_PATTERNS)


def _is_summary_title_line(line: str) -> bool:
    """判断是否为摘要字段标题（如"主要标的名称"）"""
    s = line.strip()
    return any(re.search(p, s) for p in SUMMARY_TITLE_PATTERNS)


def _is_keyword_line(line: str) -> bool:
    s = line.strip()
    return any(k in s for k in KEYWORDS)


def _is_md_table_line(line: str) -> bool:
    return bool(MD_TABLE_LINE_RE.match(line))


def _is_html_table_start(line: str) -> bool:
    return bool(HTML_TABLE_START_RE.search(line))


def _is_html_table_end(line: str) -> bool:
    return bool(HTML_TABLE_END_RE.search(line))


def _sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", errors="ignore")).hexdigest()[:12]


def _safe_slug(name: str) -> str:
    """
    把 source(md 文件名) 变成文件系统安全的 slug。
    同时加 hash，避免中文/重复名导致冲突。
    """
    base = re.sub(r"[^0-9a-zA-Z]+", "_", name).strip("_")
    if not base:
        base = "doc"
    h = hashlib.sha1(name.encode("utf-8", errors="ignore")).hexdigest()[:8]
    return f"{base}_{h}"


def _should_skip_md(p: Path) -> bool:
    return p.name.upper() == "INDEX.MD"


def _scan_blocks_from_md(md_path: Path) -> List[Dict[str, Any]]:
    lines = md_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    n = len(lines)
    i = 0
    blocks: List[Dict[str, Any]] = []

    while i < n:
        line = lines[i].strip()

        # 1) HTML 表格块：从 <table> 到 </table>（最高优先级）
        if _is_html_table_start(line):
            start = i
            j = i
            found_end = False
            while j < n:
                if _is_html_table_end(lines[j]):
                    found_end = True
                    j += 1
                    break
                j += 1
            end = j if found_end else min(i + 12, n)
            text = "\n".join(lines[start:end]).strip()
            if text:
                blocks.append({
                    "block_type": "html_table_block",
                    "source": md_path.name,
                    "start_line": start + 1,
                    "end_line": end,
                    "text": text,
                })
            i = end
            continue

        # 2) Markdown 表格块：连续 |...| 行
        if _is_md_table_line(line):
            start = i
            j = i
            while j < n and _is_md_table_line(lines[j]):
                j += 1
            if j - start >= 2:
                text = "\n".join(lines[start:j]).strip()
                blocks.append({
                    "block_type": "md_table_block",
                    "source": md_path.name,
                    "start_line": start + 1,
                    "end_line": j,
                    "text": text,
                })
            i = j
            continue

        # 3) 标题块：标题命中，向下取 40 行
        if _is_title_line(line):
            start = i
            end = min(i + 40, n)
            text = "\n".join(lines[start:end]).strip()
            if text:
                is_summary = _is_summary_title_line(line)
                blocks.append({
                    "block_type": "title_block",
                    "source": md_path.name,
                    "start_line": start + 1,
                    "end_line": end,
                    "title": line,
                    "text": text,
                    "is_summary": is_summary,  # 标记是否为摘要块
                })
            i = end
            continue

        # 4) 关键词块：命中行上下各 8 行（最低优先级）
        #    如果关键词块范围内包含 HTML 表格，拆分为独立的表格块
        if _is_keyword_line(line):
            start = max(i - 8, 0)
            end = min(i + 9, n)

            # 检查范围内是否嵌有 <table>
            range_text = "\n".join(lines[start:end])
            if "<table" in range_text.lower():
                # 拆分：将范围内所有表格各自提取为 html_table_block，
                # 表格之间或表格后的非表格文本视情况输出为 keyword_block
                pre_lines: List[tuple] = []
                current_table: List[tuple] = []
                between_lines: List[tuple] = []  # 两张表之间的非表格行
                in_table = False
                first_table_done = False

                for li in range(start, end):
                    raw_line = lines[li]
                    if not in_table and _is_html_table_start(raw_line):
                        in_table = True
                        first_table_done = True
                    if in_table:
                        current_table.append((li, raw_line))
                        if _is_html_table_end(raw_line):
                            in_table = False
                            # 把本张完整表格追加为独立 html_table_block
                            t_text = "\n".join(l for _, l in current_table).strip()
                            if t_text:
                                blocks.append({
                                    "block_type": "html_table_block",
                                    "source": md_path.name,
                                    "start_line": current_table[0][0] + 1,
                                    "end_line": current_table[-1][0] + 1,
                                    "text": t_text,
                                })
                            current_table = []
                            between_lines = []  # 重置表间缓冲
                    else:
                        if first_table_done:
                            between_lines.append((li, raw_line))
                        else:
                            pre_lines.append((li, raw_line))

                # 输出表格前的关键词块（如果非空）
                if pre_lines:
                    pre_text = "\n".join(l for _, l in pre_lines).strip()
                    if pre_text:
                        blocks.append({
                            "block_type": "keyword_block",
                            "source": md_path.name,
                            "start_line": pre_lines[0][0] + 1,
                            "end_line": pre_lines[-1][0] + 1,
                            "hit": line,
                            "text": pre_text,
                        })
            else:
                text = "\n".join(lines[start:end]).strip()
                if text:
                    blocks.append({
                        "block_type": "keyword_block",
                        "source": md_path.name,
                        "start_line": start + 1,
                        "end_line": end,
                        "hit": line,
                        "text": text,
                    })
            i = end
            continue

        i += 1

    return blocks


def _dedup_blocks(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    uniq: List[Dict[str, Any]] = []
    seen = set()
    for b in blocks:
        h = _sha1(b["text"])
        if h in seen:
            continue
        seen.add(h)
        b["block_id"] = h
        uniq.append(b)
    return uniq


def _block_sort_key(b: Dict[str, Any]) -> tuple:
    """
    排序权重：表格块在前，摘要块在后，其余按原始位置。
    返回 (priority, start_line)，越小越靠前。

    priority:
      0 = html_table_block / md_table_block（表格最高优先级）
      1 = keyword_block / 普通 title_block
      2 = 摘要 title_block（主要标的名称 等）
    """
    bt = b.get("block_type", "")
    is_summary = b.get("is_summary", False)

    if bt in ("html_table_block", "md_table_block"):
        priority = 0
    elif is_summary:
        priority = 2
    else:
        priority = 1

    return (priority, b.get("start_line", 0))


def _write_candidates_files(
    blocks: List[Dict[str, Any]],
    out_candidates_md: Path,
    out_evidence_map: Path,
) -> None:
    out_md_lines: List[str] = ["# EXTRACT CANDIDATES\n"]
    for b in blocks:
        meta = {
            "block_id": b["block_id"],
            "type": b["block_type"],
            "source": b["source"],
            "start_line": b["start_line"],
            "end_line": b["end_line"],
        }
        out_md_lines.append(f"\n<!--BLOCK_META {json.dumps(meta, ensure_ascii=False)} -->\n")

        # 摘要块添加显式标注，提醒 LLM 不要只看这里
        if b.get("is_summary"):
            out_md_lines.append("【注意：以下为合同摘要字段，若后文存在明细表格，应以表格为准】\n")

        out_md_lines.append(b["text"])
        out_md_lines.append("\n\n---\n")

    out_candidates_md.write_text(
        "\n".join(out_md_lines).strip() + "\n",
        encoding="utf-8",
    )

    evidence = [
        {
            "block_id": b["block_id"],
            "type": b["block_type"],
            "source": b["source"],
            "start_line": b["start_line"],
            "end_line": b["end_line"],
        }
        for b in blocks
    ]
    out_evidence_map.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _count_table_rows_in_candidates(candidates_md_path: Path) -> int:
    """
    统计 candidates.md 中“可抽取标的明细表”的数据行数。

    关键约束：
    - 只统计包含明细列头的表（如：标的名称/规格型号/数量/单价/金额）
    - 排除供应商信息表（如：成交供应商名称/地址/供应商）
    - 同一张表若在候选中重复出现，按表头+数据行去重
    """
    if not candidates_md_path.exists():
        return 0

    text = candidates_md_path.read_text(encoding="utf-8", errors="ignore")

    def _is_summary_row(s: str) -> bool:
        return bool(re.search(r"总价|合计|总计", s or ""))

    def _is_detail_header(s: str) -> bool:
        if not s:
            return False
        hit = [
            "标的", "品种", "名称", "规格", "型号", "数量", "单位", "单价", "金额", "总价", "成交价",
        ]
        score = sum(1 for k in hit if k in s)
        return score >= 3

    def _is_supplier_header(s: str) -> bool:
        if not s:
            return False
        bad = ["成交供应商", "中标供应商", "供应商名称", "供应商地址", "地址", "统一社会信用代码"]
        return any(k in s for k in bad)

    total_rows = 0
    seen_tables = set()

    # ---------- HTML 表格 ----------
    table_blocks = re.findall(r"<table\b[\s\S]*?</table>", text, re.IGNORECASE)
    for table in table_blocks:
        tr_blocks = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.IGNORECASE | re.DOTALL)
        if not tr_blocks:
            continue

        header_text = ""
        data_rows = []
        for tr in tr_blocks:
            row_text = re.sub(r"<[^>]+>", " ", tr)
            row_text = re.sub(r"\s+", " ", row_text).strip()
            if not row_text:
                continue
            if "<th" in tr.lower() and not header_text:
                header_text = row_text
                continue
            if "<td" in tr.lower() and not _is_summary_row(row_text):
                data_rows.append(row_text)

        if not header_text and data_rows:
            header_text = data_rows[0]

        if not _is_detail_header(header_text):
            continue
        if _is_supplier_header(header_text):
            continue

        table_key = ("html", header_text, tuple(data_rows))
        if table_key in seen_tables:
            continue
        seen_tables.add(table_key)

        total_rows += len(data_rows)

    # ---------- Markdown 表格 ----------
    lines = text.splitlines()
    i = 0
    n = len(lines)
    while i < n:
        if not MD_TABLE_LINE_RE.match(lines[i]):
            i += 1
            continue

        start = i
        while i < n and MD_TABLE_LINE_RE.match(lines[i]):
            i += 1
        block = lines[start:i]
        if len(block) < 2:
            continue

        header = block[0]
        data_rows = block[2:] if len(block) >= 2 else []

        header_text = re.sub(r"\|", " ", header)
        header_text = re.sub(r"\s+", " ", header_text).strip()
        if not _is_detail_header(header_text):
            continue
        if _is_supplier_header(header_text):
            continue

        cleaned_rows = []
        for r in data_rows:
            if _is_summary_row(r):
                continue
            rr = re.sub(r"\|", " ", r)
            rr = re.sub(r"\s+", " ", rr).strip()
            if rr:
                cleaned_rows.append(rr)

        table_key = ("md", header_text, tuple(cleaned_rows))
        if table_key in seen_tables:
            continue
        seen_tables.add(table_key)

        total_rows += len(cleaned_rows)

    return total_rows


def build_candidates(task_id: str, parsed_dir: Path, candidates_dir: Path, logs_dir: Path) -> None:
    """
    生成候选块 + 证据映射。

    ✅ 始终生成（兼容旧逻辑）：
      - candidates/extract_candidates.md
      - candidates/evidence_map.json

    ✅ 当 parsed 里存在多个来源 md（公告+附件）时，额外生成按 source 分组的 candidates：
      - candidates/extract_candidates.<slug>.md
      - candidates/evidence_map.<slug>.json
      - candidates/candidates_sources.json（告诉下游有哪些 source + 对应文件）

    ✅ 当只有公告文件（单来源）时：不分组（你要求）
    """
    task_log = get_task_logger(logs_dir / "preprocess.log")
    task_log.info(f"preprocess start | task_id={task_id} | parsed_dir={parsed_dir}")

    blocks_all: List[Dict[str, Any]] = []
    md_files = [p for p in sorted(parsed_dir.glob("*.md")) if not _should_skip_md(p)]

    for md_path in md_files:
        try:
            blocks_all.extend(_scan_blocks_from_md(md_path))
        except Exception as e:
            task_log.warning(f"scan md failed | file={md_path.name} | err={e}")
            continue

    uniq_all = _dedup_blocks(blocks_all)

    # 排序：表格块在前，摘要块在后
    uniq_all.sort(key=_block_sort_key)

    candidates_dir.mkdir(parents=True, exist_ok=True)

    # 1) 输出全量 candidates（兼容旧逻辑）
    _write_candidates_files(
        blocks=uniq_all,
        out_candidates_md=candidates_dir / "extract_candidates.md",
        out_evidence_map=candidates_dir / "evidence_map.json",
    )

    sources = sorted({b["source"] for b in uniq_all})

    # 2) 单来源：不分组
    if len(sources) <= 1:
        task_log.info(f"preprocess done | task_id={task_id} | blocks={len(uniq_all)} | sources=1 | grouped=0")
        src_map = candidates_dir / "candidates_sources.json"
        if src_map.exists():
            try:
                src_map.unlink()
            except Exception:
                pass
        return

    # 3) 多来源：按 source 输出分组 candidates + mapping
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for b in uniq_all:
        groups.setdefault(b["source"], []).append(b)

    sources_payload: List[Dict[str, Any]] = []
    for src in sources:
        slug = _safe_slug(src)
        out_md = candidates_dir / f"extract_candidates.{slug}.md"
        out_map = candidates_dir / f"evidence_map.{slug}.json"

        group_blocks = groups.get(src, [])
        group_blocks.sort(key=_block_sort_key)

        _write_candidates_files(
            blocks=group_blocks,
            out_candidates_md=out_md,
            out_evidence_map=out_map,
        )

        sources_payload.append({
            "source": src,
            "slug": slug,
            "candidates_md": out_md.name,
            "evidence_map": out_map.name,
        })

    (candidates_dir / "candidates_sources.json").write_text(
        json.dumps({"task_id": task_id, "sources": sources_payload}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    task_log.info(
        f"preprocess done | task_id={task_id} | blocks={len(uniq_all)} | sources={len(sources)} | grouped=1"
    )