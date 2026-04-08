from pathlib import Path
from backend.app.core.config import settings

def tasks_dir() -> Path:
    return Path(settings.paths.tasks_dir)

def task_dir(task_id: str) -> Path:
    return tasks_dir() / task_id

def ensure_task_dirs(task_id: str) -> dict:
    base = task_dir(task_id)
    d = {
        "base": base,
        "raw": base / "raw",
        "parsed": base / "parsed",
        "candidates": base / "candidates",
        "result": base / "result",
        "logs": base / "logs",
    }
    for p in d.values():
        p.mkdir(parents=True, exist_ok=True)
    return d
