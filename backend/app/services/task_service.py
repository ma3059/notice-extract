import json
from datetime import datetime
from pathlib import Path
from backend.app.core.paths import ensure_task_dirs, task_dir
from backend.app.schemas.task import TaskMeta

def now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"

def create_task(task_id: str) -> TaskMeta:
    dirs = ensure_task_dirs(task_id)
    meta_path = dirs["base"] / "meta.json"
    meta = TaskMeta(task_id=task_id, status="created", created_at=now_iso(), updated_at=now_iso())
    meta_path.write_text(
    json.dumps(meta.model_dump(), indent=2, ensure_ascii=False),
    encoding="utf-8"
)
    return meta

def load_meta(task_id: str) -> TaskMeta:
    p = task_dir(task_id) / "meta.json"
    if not p.exists():
        raise FileNotFoundError(f"meta not found: {p}")
    return TaskMeta(**json.loads(p.read_text(encoding="utf-8")))

def update_status(task_id: str, status: str, detail: dict | None = None) -> TaskMeta:
    meta = load_meta(task_id)
    meta.status = status  # type: ignore
    meta.updated_at = now_iso()
    meta.detail = detail
    p = task_dir(task_id) / "meta.json"
    p.write_text(
    json.dumps(meta.model_dump(), ensure_ascii=False, indent=2),
    encoding="utf-8",
) 
    return meta
