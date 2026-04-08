from __future__ import annotations

from typing import Dict, Any, List, Optional, Sequence
import math
import re
from pathlib import Path


def _to_float(x: Any) -> Optional[float]:
    if x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    try:
        s = str(x).strip().replace(",", "")
        if s == "" or s == "-" or s.lower() == "null":
            return None
        return float(s)
    except Exception:
        return None


def _round_money(x: float) -> float:
    return round(float(x), 2)


def _strip_html(text: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    t = re.sub(r"</tr\s*>", "\n", t, flags=re.I)
    t = re.sub(r"</td\s*>", " ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t


def check_amount(item: Dict[str, Any], tol: float = 0.01) -> Dict[str, Any]:
    """
    这里只校验“单行总金额 = 数量 × 单价”
    不再使用“包总价”参与单行校验。
    """
    qty = _to_float(item.get("数量"))
    price = _to_float(item.get("单价"))
    total = _to_float(item.get("总金额"))

    if qty is None or price is None or total is None:
        return {"amount_check": "skip", "diff": None}

    diff = qty * price - total
    if math.isfinite(diff) and abs(diff) <= tol:
        return {"amount_check": "pass", "diff": round(diff, 6)}
    return {"amount_check": "fail", "diff": round(diff, 6)}


SUPPLIER_PATTERNS = [
    r"(?:成交供应商名称|成交供应商|中标供应商|中标（成交）供应商名称|成交人|中标单位|成交单位|供应商名称)\s*[:：]\s*([^\n，。,；;（）()]+)",
    r"(?:成交供应商名称|成交供应商|供应商名称)\s*为\s*([^\n，。,；;（）()]+)",
    r"(?:乙方|供应商)\s*[:：]\s*([^\n，。,；;（）()]+)",
]

MANUFACTURER_PATTERNS = [
    r"(?:生产厂家|厂家|制造商)\s*[:：]\s*([^\n，。,；;（）()]+)",
]

BRAND_PATTERNS = [
    r"(?:品牌)\s*[:：]\s*([^\n，。,；;（）()]+)",
]


def _clean_name(s: str) -> Optional[str]:
    s = re.sub(r"\s+", " ", (s or "").strip())
    s = re.split(r"[，。,；;（(]", s)[0].strip()
    return s or None


def _looks_like_geo_name(s: str) -> bool:
    """
    判断一个字符串是否明显像地名/地址，而不是厂家/品牌。
    目标：过滤“北京”“广东”“清远市”“xx区xx路”等被误填到生产厂家里的值。
    """
    if not s:
        return False

    text = str(s).strip()
    if not text:
        return False

    # 明显纯地名
    banned_geo = {
        "北京", "上海", "广州", "深圳", "清远",
        "广东", "江苏", "浙江", "中国",
        "北京市", "上海市", "广州市", "深圳市", "清远市",
        "广东省", "江苏省", "浙江省"
    }
    if text in banned_geo:
        return True

    # 明显地址/地区关键词
    geo_keywords = [
        "省", "市", "区", "县", "镇", "乡", "村", "街道", "大道", "路", "街", "巷",
        "号", "栋", "楼", "室"
    ]
    if any(k in text for k in geo_keywords) and len(text) <= 20:
        # 像“北京市”“广东省”“清远市”这种
        # 也像“清远市清城区”这种短地址
        return True

    return False


def normalize_manufacturer(v: Any) -> str:
    """
    生产厂家后处理归一化：
    - 缺失/空值 -> "-"
    - 纯地名/短地址 -> "-"
    - 避免把“北京”“广东”“清远市”之类留在生产厂家
    """
    if v is None:
        return "-"

    s = str(v).strip()
    if s == "" or s == "-" or s.lower() == "null":
        return "-"

    # 纯地名 / 短地址，直接打回
    if _looks_like_geo_name(s):
        return "-"

    # 太短且又不像公司/品牌/厂商名，也打回
    company_like_keywords = [
        "公司", "厂", "集团", "科技", "股份", "有限", "制造", "品牌", "软件", "办公"
    ]
    if len(s) <= 3 and not any(k in s for k in company_like_keywords):
        return "-"

    return s


def normalize_quality_tier(v: Any) -> str:
    """
    质量层次只允许：国产 / 进口 / -
    """
    if v is None:
        return "-"
    s = str(v).strip()
    if s in {"国产", "进口"}:
        return s
    return "-"


def extract_supplier_from_text(full_text: str) -> Optional[str]:
    if not full_text:
        return None
    t = _strip_html(full_text.replace("\r", ""))

    for pat in SUPPLIER_PATTERNS:
        m = re.search(pat, t)
        if m:
            name = _clean_name(m.group(1))
            if name:
                return name
    return None


def extract_manufacturer_or_brand_from_text(full_text: str) -> Optional[str]:
    """
    生产厂家兜底逻辑：
    1. 先找 生产厂家 / 厂家 / 制造商
    2. 没有再找 品牌
    3. 还没有就返回 None

    注意：
    - 明显地名/地址不能作为生产厂家返回
    - “产地”不是“生产厂家”
    """
    if not full_text:
        return None
    t = _strip_html(full_text.replace("\r", ""))

    for pat in MANUFACTURER_PATTERNS:
        m = re.search(pat, t)
        if m:
            v = _clean_name(m.group(1))
            if v:
                v = normalize_manufacturer(v)
                if v != "-":
                    return v

    for pat in BRAND_PATTERNS:
        m = re.search(pat, t)
        if m:
            v = _clean_name(m.group(1))
            if v:
                v = normalize_manufacturer(v)
                if v != "-":
                    return v

    return None


def normalize_currency(full_text: str, item: Dict[str, Any]) -> None:
    t = _strip_html(full_text or "")

    if any(x in t for x in ["USD", "美元", "$"]):
        if item.get("货币类型") in (None, "", "-", "元", "人民币元"):
            item["货币类型"] = "美元"
        return

    if any(x in t for x in ["人民币", "（人民币）", "CNY", "¥"]):
        item["货币类型"] = "人民币"
        return

    if "元" in t and item.get("货币类型") in (None, "", "-", "元", "人民币元"):
        item["货币类型"] = "人民币"


_SPEC_QTY_UNIT_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[（(]([^（）()]{1,6})[)）]\s*$")


def normalize_qty_unit_spec(item: Dict[str, Any]) -> None:
    spec = item.get("规格")
    if spec is None:
        return
    if not isinstance(spec, str):
        spec = str(spec)

    m = _SPEC_QTY_UNIT_RE.match(spec)
    if not m:
        return

    qty_s, unit = m.group(1), m.group(2).strip()

    if item.get("数量") in (None, "", "-", "null"):
        qty = _to_float(qty_s)
        if qty is not None:
            item["数量"] = int(qty) if float(qty).is_integer() else qty

    if item.get("计量单位") in (None, "", "-", "null"):
        item["计量单位"] = unit or "-"

    item["规格"] = "-"


def fill_string_dashes(item: Dict[str, Any]) -> None:
    string_fields = [
        "品种名称",
        "规格",
        "型号",
        "计量单位",
        "生产厂家",
        "中标企业",
        "代理机构",
        "货币类型",
        "质保期",
        "价格备注",
        "质量层次",
        "类型",
    ]
    for k in string_fields:
        v = item.get(k)
        if v is None:
            item[k] = "-"
            continue
        if isinstance(v, str):
            if v.strip() == "" or v.strip().lower() == "null":
                item[k] = "-"
        else:
            s = str(v).strip()
            item[k] = s if s and s.lower() != "null" else "-"


def _is_fee_row(name: Optional[str]) -> bool:
    if not name:
        return False
    s = str(name)
    return any(k in s for k in ["运费", "运输", "快递", "邮费", "物流"])


def _load_full_text(parsed_dir: Path, allowed_sources: Optional[Sequence[str]] = None) -> str:
    parts: List[str] = []
    allowed = set(allowed_sources) if allowed_sources else None

    for p in sorted(parsed_dir.glob("*.md")):
        if p.name.upper() == "INDEX.MD":
            continue
        if allowed is not None and p.name not in allowed:
            continue
        try:
            parts.append(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
    return "\n".join(parts)


def compute_package_total(items: List[Dict[str, Any]]) -> Optional[float]:
    """
    总包价 = 各产品 (数量 × 单价) 之和
    仅统计同时具备数量和单价的有效产品行。
    """
    total = 0.0
    used = 0

    for it in items:
        if not isinstance(it, dict):
            continue

        qty = _to_float(it.get("数量"))
        price = _to_float(it.get("单价"))
        if qty is None or price is None:
            continue

        part = qty * price
        if not math.isfinite(part):
            continue

        total += part
        used += 1

    if used <= 0:
        return None
    return _round_money(total)


def assign_package_total_middle_row_only(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    模拟前端表格“纵向合并”的效果：
    - 只在中间那一行显示一个总包价
    - 其他行全部置空
    例：
      3 行 -> 显示在 index=1
      4 行 -> 显示在 index=2
    """
    if not items:
        return items

    pkg_total = compute_package_total(items)
    middle_idx = len(items) // 2

    for idx, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        if idx == middle_idx:
            it["包总价"] = pkg_total
        else:
            it["包总价"] = None

    return items


def postprocess_items(
    raw_items: List[Dict[str, Any]],
    parsed_dir: Path,
    allowed_sources: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """
    支持按 source 分组防串字段：
    - supplier/币种/生产厂家兜底仅在 allowed_sources 对应全文里做
    """
    full_text = _load_full_text(parsed_dir, allowed_sources=allowed_sources)
    supplier = extract_supplier_from_text(full_text)
    manufacturer_or_brand = extract_manufacturer_or_brand_from_text(full_text)

    out: List[Dict[str, Any]] = []
    for it in raw_items:
        if not isinstance(it, dict):
            continue

        if _is_fee_row(it.get("品种名称")):
            continue

        # 中标企业兜底
        if supplier and it.get("中标企业") in (None, "", "-", "null"):
            it["中标企业"] = supplier

        # 生产厂家兜底：仅用“生产厂家/厂家/制造商/品牌”提取结果
        if manufacturer_or_brand and it.get("生产厂家") in (None, "", "-", "null"):
            it["生产厂家"] = manufacturer_or_brand

        normalize_qty_unit_spec(it)
        normalize_currency(full_text, it)
        fill_string_dashes(it)

        # 生产厂家最终强归一化：无论模型阶段还是兜底阶段给了什么，都过滤一次
        it["生产厂家"] = normalize_manufacturer(it.get("生产厂家"))

        # 质量层次最终归一化：只允许 国产 / 进口 / -
        it["质量层次"] = normalize_quality_tier(it.get("质量层次"))

        if str(it.get("包总价")).strip() in {"-1", "-1.0"}:
            it["包总价"] = None

        out.append(it)

    return out