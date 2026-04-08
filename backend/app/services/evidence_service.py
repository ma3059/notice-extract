from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

BLOCK_META_RE = re.compile(r"<!--BLOCK_META\s+(.*?)\s+-->")


def _load_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _parse_blocks(candidates_md_text: str) -> List[Dict[str, Any]]:
    lines = candidates_md_text.splitlines()
    blocks: List[Dict[str, Any]] = []
    cur_meta: Optional[Dict[str, Any]] = None
    cur_text: List[str] = []

    def flush() -> None:
        nonlocal cur_meta, cur_text
        if cur_meta and cur_text:
            blocks.append({"meta": cur_meta, "text": "\n".join(cur_text).strip()})
        cur_meta = None
        cur_text = []

    for line in lines:
        m = BLOCK_META_RE.search(line)
        if m:
            flush()
            cur_meta = json.loads(m.group(1))
            continue
        if line.strip() == "---":
            flush()
            continue
        if cur_meta is not None:
            cur_text.append(line)

    flush()
    return blocks


def _value_to_search_str(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return str(v).replace(",", "")
    s = str(v).strip()
    return s if s else None


def _is_table_type(t: str) -> bool:
    t = (t or "").lower()
    return "table" in t  # 兼容 html_table_block / md_table_block


def _best_block_for_value(blocks: List[Dict[str, Any]], value: str) -> Optional[Dict[str, Any]]:
    hits: List[Tuple[int, int, Dict[str, Any]]] = []
    for b in blocks:
        text = b["text"]
        meta = b["meta"]
        tnorm = text.replace(",", "")
        vnorm = value.replace(",", "")
        count = tnorm.count(vnorm)
        if count > 0:
            pri = 0 if _is_table_type(str(meta.get("type", ""))) else 1
            hits.append((pri, -count, b))
    if not hits:
        return None
    hits.sort(key=lambda x: (x[0], x[1]))
    return hits[0][2]


def attach_evidence_to_items(
    items: List[Dict[str, Any]],
    candidates_md_path: Path,
    evidence_map_path: Path,
    parsed_dir: Path,
) -> List[Dict[str, Any]]:
    candidates_text = candidates_md_path.read_text(encoding="utf-8", errors="ignore")
    blocks = _parse_blocks(candidates_text)
    evidence_map = {e["block_id"]: e for e in _load_json(evidence_map_path)}

    fields = [
        "类型", "质量层次",
        "品种名称", "规格", "型号", "计量单位",
        "生产厂家", "中标企业",
        "数量", "单价", "总金额", "包总价",
        "货币类型", "质保期",
        "价格备注",
    ]

    for it in items:
        ev_list = []
        for f in fields:
            v = it.get(f)
            sv = _value_to_search_str(v)
            if not sv:
                continue
            b = _best_block_for_value(blocks, sv)
            if not b:
                continue

            meta = b["meta"]
            bid = meta.get("block_id")
            e = evidence_map.get(bid) if bid else None
            if not e:
                continue

            snippet = b["text"]
            if len(snippet) > 1200:
                snippet = snippet[:1200] + "..."

            ev_list.append({
                "field": f,
                "source": e["source"],
                "start_line": e["start_line"],
                "end_line": e["end_line"],
                "snippet": snippet,
                "block_id": bid,
            })

        it["evidence"] = ev_list
    return items


def get_field_evidence(task_dir: Path, item_index: int, field: str) -> Dict[str, Any]:
    resp = json.loads((task_dir / "result" / "response.json").read_text(encoding="utf-8"))
    items = resp.get("items", [])
    if item_index < 0 or item_index >= len(items):
        raise IndexError("item_index out of range")
    it = items[item_index]
    ev = [x for x in it.get("evidence", []) if x.get("field") == field]
    return {"task_id": resp.get("task_id"), "item_index": item_index, "field": field, "evidence": ev}