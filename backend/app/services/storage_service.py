from pathlib import Path
from typing import List
from fastapi import UploadFile
from backend.app.core.paths import ensure_task_dirs

async def save_uploads(task_id: str, notice: UploadFile, attachments: List[UploadFile]) -> List[str]:
    dirs = ensure_task_dirs(task_id)
    saved = []

    # notice
    notice_path = dirs["raw"] / f"notice_{notice.filename}"
    content = await notice.read()
    notice_path.write_bytes(content)
    saved.append(str(notice_path))

    # attachments
    att_dir = dirs["raw"] / "attachments"
    att_dir.mkdir(parents=True, exist_ok=True)
    for f in attachments:
        p = att_dir / f.filename
        p.write_bytes(await f.read())
        saved.append(str(p))
    return saved
