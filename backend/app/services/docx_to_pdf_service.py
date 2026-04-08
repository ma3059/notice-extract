from __future__ import annotations

from pathlib import Path
import subprocess
import logging

log = logging.getLogger("docx_to_pdf_service")


def docx_to_pdf(docx_path: Path, out_dir: Path) -> Path:
    """
    Convert docx to pdf using LibreOffice (soffice) in headless mode.

    Returns:
        Path to generated pdf: out_dir/<stem>.pdf
    """
    if not docx_path.exists():
        raise FileNotFoundError(str(docx_path))
    if docx_path.suffix.lower() != ".docx":
        raise ValueError(f"Not a docx file: {docx_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = out_dir / f"{docx_path.stem}.pdf"

    # 缓存：如果 pdf 已存在且比 docx 新，直接复用
    if pdf_path.exists() and pdf_path.stat().st_mtime >= docx_path.stat().st_mtime and pdf_path.stat().st_size > 1000:
        log.info("docx->pdf cache hit | docx=%s | pdf=%s", docx_path.name, pdf_path.name)
        return pdf_path

    cmd = [
        "soffice",
        "--headless",
        "--nologo",
        "--nolockcheck",
        "--norestore",
        "--convert-to", "pdf",
        "--outdir", str(out_dir),
        str(docx_path),
    ]
    log.info("docx->pdf start | cmd=%s", " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True)

    if p.returncode != 0:
        raise RuntimeError(f"docx->pdf failed: {p.stderr or p.stdout}")

    if not pdf_path.exists() or pdf_path.stat().st_size < 1000:
        raise RuntimeError(f"docx->pdf produced invalid pdf: {pdf_path}")

    log.info("docx->pdf ok | docx=%s | pdf=%s | size=%d", docx_path.name, pdf_path.name, pdf_path.stat().st_size)
    return pdf_path
