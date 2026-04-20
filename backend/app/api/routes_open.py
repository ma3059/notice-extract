"""
Open API 路由：供外部系统对接，提供任务创建、公告上传、附件上传、启动处理、获取结果五个接口。
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import unquote, urlparse

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, HttpUrl

from backend.app.core.paths import ensure_task_dirs, task_dir
from backend.app.pipelines.open_run_pipeline import run_open
from backend.app.services.html_to_md_service import html_to_markdown
from backend.app.services.task_service import create_task, load_meta

router = APIRouter(prefix="/api/open", tags=["open"])

_SUPPORTED_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".docx"}


# ─────────────────────────────────────────────────────────────────────────────
# Schemas
# ─────────────────────────────────────────────────────────────────────────────


class CreateTaskResponse(BaseModel):
    task_id: str
    status: str


class NoticeRequest(BaseModel):
    html: str


class NoticeResponse(BaseModel):
    task_id: str
    status: str
    chars: int


class AttachmentRequest(BaseModel):
    url: HttpUrl


class AttachmentResponse(BaseModel):
    task_id: str
    filename: str
    status: str


class RunRequest(BaseModel):
    force: bool = False


class RunResponse(BaseModel):
    task_id: str
    status: str
    message: str


class ResultResponse(BaseModel):
    task_id: str
    status: str
    progress: Optional[int] = None
    stage: Optional[str] = None
    message: Optional[str] = None
    error: Optional[str] = None
    items: Optional[List[Dict[str, Any]]] = None


# ─────────────────────────────────────────────────────────────────────────────
# 1. 创建任务
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/tasks", response_model=CreateTaskResponse, summary="创建任务")
async def create_open_task() -> CreateTaskResponse:
    """
    为外部系统创建一个新任务，返回 task_id。
    后续的公告上传、附件上传、启动处理都依赖此 task_id。
    """
    task_id = f"task_{uuid.uuid4().hex[:12]}"
    create_task(task_id)
    return CreateTaskResponse(task_id=task_id, status="created")


# ─────────────────────────────────────────────────────────────────────────────
# 2. 上传公告（HTML 文本）
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/tasks/{task_id}/notice", response_model=NoticeResponse, summary="上传公告 HTML 文本")
async def upload_notice(task_id: str, body: NoticeRequest) -> NoticeResponse:
    """
    接收 HTML 格式的公告文本，转换为 Markdown 后保存至 parsed/notice.md。
    公告不需要经过 MinerU 解析，直接参与后续抽取。
    """
    _require_task(task_id)

    html = body.html.strip()
    if not html:
        raise HTTPException(status_code=400, detail="html 字段不能为空")

    md_text = html_to_markdown(html)
    if not md_text.strip():
        raise HTTPException(status_code=400, detail="HTML 转换后内容为空，请检查输入")

    dirs = ensure_task_dirs(task_id)
    notice_md = dirs["parsed"] / "notice.md"
    notice_md.write_text(md_text, encoding="utf-8")

    return NoticeResponse(task_id=task_id, status="notice_saved", chars=len(md_text))


# ─────────────────────────────────────────────────────────────────────────────
# 3. 上传附件（文件，可多次调用）
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/tasks/{task_id}/attachments", response_model=AttachmentResponse, summary="通过下载链接添加附件")
async def upload_attachment(task_id: str, body: AttachmentRequest) -> AttachmentResponse:
    """
    传入附件文件的 HTTP/HTTPS 下载链接，服务端自动下载并保存。
    一个任务可以多次调用，每次传一个链接。
    附件将在 run 阶段由 MinerU 解析为 Markdown 参与抽取。
    """
    _require_task(task_id)

    url_str = str(body.url)

    # 下载文件，自动处理 ASP.NET WebForms 两步表单下载
    try:
        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
            resp = await client.get(url_str)
            resp.raise_for_status()

            # 检测是否返回了 ASP.NET WebForms 表单页（需要二次 POST）
            ct = resp.headers.get("content-type", "")
            if "text/html" in ct:
                viewstate = _extract_aspnet_viewstate(resp.text)
                if viewstate is not None:
                    vsg = _extract_aspnet_field(resp.text, "__VIEWSTATEGENERATOR")
                    # 用同一个 client（保留 Cookie）POST 表单
                    resp = await client.post(
                        url_str,
                        data={
                            "__VIEWSTATE": viewstate,
                            "__VIEWSTATEGENERATOR": vsg or "",
                        },
                        headers={"Referer": url_str},
                        follow_redirects=True,
                    )
                    resp.raise_for_status()

            content = resp.content
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=400, detail=f"下载附件失败，HTTP {e.response.status_code}：{url_str}")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"下载附件失败：{e}")

    # 优先从 Content-Disposition 响应头取文件名
    filename = _filename_from_headers(resp.headers)

    # 回退1：从 URL 路径取（仅当路径有有效扩展名时才用）
    if not filename or Path(filename).suffix.lower() not in _SUPPORTED_SUFFIXES:
        parsed = urlparse(url_str)
        url_name = unquote(Path(parsed.path).name)
        if url_name and Path(url_name).suffix.lower() in _SUPPORTED_SUFFIXES:
            filename = url_name

    # 回退2：从 Content-Type 推断扩展名
    if not filename or Path(filename).suffix.lower() not in _SUPPORTED_SUFFIXES:
        ext = _ext_from_content_type(resp.headers.get("content-type", ""))
        base = Path(filename).stem if filename else "attachment"
        if ext:
            filename = f"{base}{ext}"

    # 最终兜底
    if not filename:
        filename = "attachment"

    suffix = Path(filename).suffix.lower()
    if suffix not in _SUPPORTED_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail=f"无法识别附件格式（Content-Type: {resp.headers.get('content-type', '未知')}），支持：{', '.join(sorted(_SUPPORTED_SUFFIXES))}",
        )

    dirs = ensure_task_dirs(task_id)
    att_dir = dirs["raw"] / "attachments"
    att_dir.mkdir(parents=True, exist_ok=True)

    dest = att_dir / filename
    dest.write_bytes(content)

    return AttachmentResponse(task_id=task_id, filename=filename, status="attachment_saved")


# ─────────────────────────────────────────────────────────────────────────────
# 4. 启动处理
# ─────────────────────────────────────────────────────────────────────────────


@router.post("/tasks/{task_id}/run", response_model=RunResponse, summary="启动解析与抽取")
async def run_task(
    task_id: str,
    background_tasks: BackgroundTasks,
    body: RunRequest = RunRequest(),
) -> RunResponse:
    """
    启动任务处理流程（解析附件 + LLM 抽取，一次完成）。
    调用后立即返回，处理在后台异步执行。
    通过 GET /api/open/tasks/{task_id}/result 轮询进度和结果。
    """
    meta = _require_task(task_id)

    if meta.status in ("parsing", "extracting"):
        raise HTTPException(status_code=409, detail=f"任务正在处理中，当前状态：{meta.status}")

    if meta.status == "extracted" and not body.force:
        raise HTTPException(
            status_code=409,
            detail="任务已完成抽取，如需重新处理请传 force=true",
        )

    dirs = ensure_task_dirs(task_id)
    notice_md = dirs["parsed"] / "notice.md"
    att_dir = dirs["raw"] / "attachments"
    has_notice = notice_md.exists() and notice_md.stat().st_size > 0
    has_attachments = att_dir.exists() and any(att_dir.iterdir())

    if not has_notice and not has_attachments:
        raise HTTPException(
            status_code=400,
            detail="请先上传公告文本或附件，再启动处理",
        )

    background_tasks.add_task(run_open, task_id, body.force)

    return RunResponse(task_id=task_id, status="processing", message="任务已接受，正在后台处理")


# ─────────────────────────────────────────────────────────────────────────────
# 5. 获取结果
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/tasks/{task_id}/result", response_model=ResultResponse, summary="获取处理结果")
async def get_result(task_id: str) -> ResultResponse:
    """
    查询任务状态和抽取结果。
    - 处理中：返回进度信息（status=parsing/extracting）
    - 完成：返回结构化 items（status=extracted）
    - 失败：返回错误信息（status=failed）
    结果中的 evidence 和 checks 字段已过滤，仅返回业务字段。
    """
    meta = _require_task(task_id)
    detail = meta.detail or {}

    if meta.status == "extracted":
        dirs = ensure_task_dirs(task_id)
        resp_path = dirs["result"] / "response.json"
        if not resp_path.exists():
            raise HTTPException(status_code=500, detail="结果文件不存在，任务可能已损坏")

        data = json.loads(resp_path.read_text(encoding="utf-8"))
        raw_items = data.get("items", [])
        items = [_strip_internal_fields(it) for it in raw_items]

        return ResultResponse(task_id=task_id, status="extracted", items=items)

    if meta.status == "failed":
        return ResultResponse(
            task_id=task_id,
            status="failed",
            error=detail.get("error", "未知错误"),
            message=detail.get("message"),
        )

    # 处理中（created / parsing / parsed / extracting）
    return ResultResponse(
        task_id=task_id,
        status=meta.status,
        progress=detail.get("progress"),
        stage=detail.get("current_stage"),
        message=detail.get("message"),
    )


# ─────────────────────────────────────────────────────────────────────────────
# 内部工具函数
# ─────────────────────────────────────────────────────────────────────────────


_CONTENT_TYPE_MAP = {
    "application/pdf": ".pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/msword": ".docx",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
}


def _extract_aspnet_field(html: str, field_name: str) -> Optional[str]:
    """从 ASP.NET WebForms 页面中提取指定隐藏字段的值，找不到返回 None。"""
    m = re.search(rf'name="{re.escape(field_name)}"[^>]+value="([^"]*)"', html)
    if m:
        return m.group(1)
    m = re.search(rf'value="([^"]*)"[^>]+name="{re.escape(field_name)}"', html)
    if m:
        return m.group(1)
    return None


def _extract_aspnet_viewstate(html: str) -> Optional[str]:
    """从 ASP.NET WebForms 页面中提取 __VIEWSTATE 值，找不到返回 None。"""
    return _extract_aspnet_field(html, "__VIEWSTATE")


def _ext_from_content_type(content_type: str) -> str:
    """从 Content-Type 推断文件扩展名，取分号前的 mime 类型部分。"""
    mime = content_type.split(";")[0].strip().lower()
    return _CONTENT_TYPE_MAP.get(mime, "")


def _filename_from_headers(headers) -> str:
    """
    从 Content-Disposition 响应头中解析文件名。
    支持格式：
      attachment; filename="xxx.pdf"
      attachment; filename*=UTF-8''xxx.pdf
    """
    cd = headers.get("content-disposition", "")
    if not cd:
        return ""

    # filename*=UTF-8''encoded_name（RFC 5987）
    m = re.search(r"filename\*\s*=\s*([^']+)''(.+)", cd, re.IGNORECASE)
    if m:
        encoding = m.group(1).strip() or "utf-8"
        try:
            return unquote(m.group(2).strip(), encoding=encoding)
        except Exception:
            pass

    # filename="name" 或 filename=name
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.IGNORECASE)
    if m:
        return unquote(m.group(1).strip())

    return ""


def _require_task(task_id: str):
    """确认任务存在，不存在则抛 404。"""
    try:
        return load_meta(task_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail=f"任务不存在：{task_id}")


_INTERNAL_FIELDS = {"evidence", "checks"}

# 业务上用 "-" 表示"无值"的字符串字段，对外统一转为 null
_STRING_FIELDS = {
    "类型", "质量层次", "品种名称", "规格", "型号", "计量单位",
    "生产厂家", "中标企业", "货币类型", "质保期", "价格备注",
}


def _strip_internal_fields(item: dict) -> dict:
    """过滤掉 evidence / checks 等内部字段，并将 '-' 空占位统一转为 null。"""
    result = {}
    for k, v in item.items():
        if k in _INTERNAL_FIELDS:
            continue
        # 字符串字段：空字符串、"-"、"null" 均转为 None
        if k in _STRING_FIELDS and isinstance(v, str):
            stripped = v.strip()
            if stripped == "" or stripped == "-" or stripped.lower() == "null":
                v = None
        result[k] = v
    return result
