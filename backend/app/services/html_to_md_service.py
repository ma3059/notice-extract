"""
将 HTML 格式公告文本转换为 Markdown，供 Open API 上传公告接口使用。
优先使用 markdownify，回退到 html2text，最后回退到纯文本剥离。
"""
from __future__ import annotations

import re


def _strip_tags(html: str) -> str:
    """最后兜底：直接剥掉所有 HTML 标签。"""
    text = re.sub(r"<[^>]+>", "", html)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&quot;", '"', text)
    text = re.sub(r"\r\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def html_to_markdown(html: str) -> str:
    """将 HTML 字符串转换为 Markdown 字符串。"""
    if not html or not html.strip():
        return ""

    # 优先尝试 markdownify
    try:
        import markdownify  # type: ignore
        md = markdownify.markdownify(html, heading_style="ATX", strip=["script", "style"])
        md = re.sub(r"\n{3,}", "\n\n", md)
        return md.strip()
    except ImportError:
        pass

    # 其次尝试 html2text
    try:
        import html2text  # type: ignore
        h = html2text.HTML2Text()
        h.ignore_links = False
        h.ignore_images = True
        h.body_width = 0
        md = h.handle(html)
        md = re.sub(r"\n{3,}", "\n\n", md)
        return md.strip()
    except ImportError:
        pass

    # 兜底：剥离标签
    return _strip_tags(html)
