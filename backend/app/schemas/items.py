from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any

class ItemSchema(BaseModel):
    类型: Optional[str] = None            # 直采 / 维保（原文无则 null）
    质量层次: Optional[str] = None        # 国 / 进 / 无（原文无则 null）

    品种名称: Optional[str] = None
    规格: Optional[str] = None
    型号: Optional[str] = None
    计量单位: Optional[str] = None

    生产厂家: Optional[str] = None
    中标企业: Optional[str] = None

    数量: Optional[float] = None
    单价: Optional[float] = None
    总金额: Optional[float] = None
    包总价: Optional[float] = None

    货币类型: Optional[str] = None        # 人民币/元/CNY/USD 等，原文无则 null
    质保期: Optional[str] = None          # 如 “3年”“36个月”，原文无则 null

    价格备注: Optional[str] = None        # ✅ 仅当出现区间价等“非单值”价格表达时记录原文片段

    evidence: List[Dict[str, Any]] = Field(default_factory=list)
    checks: Dict[str, Any] = Field(default_factory=dict)