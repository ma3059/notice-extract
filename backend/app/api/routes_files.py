from fastapi import APIRouter, HTTPException, Query
from pathlib import Path
from backend.app.core.paths import task_dir

router = APIRouter()

@router.get("/task/{task_id}/files")
def list_files(task_id: str):
    base = task_dir(task_id)
    if not base.exists():
        raise HTTPException(404, "task not found")

    def rels(p: Path):
        out = []
        for f in p.rglob("*"):
            if f.is_file():
                out.append(str(f.relative_to(base)))
        return sorted(out)

    return {
        "task_id": task_id,
        "files": {
            "parsed": rels(base / "parsed"),
            "candidates": rels(base / "candidates"),
            "result": rels(base / "result"),
            "logs": rels(base / "logs"),
        }
    }

@router.get("/task/{task_id}/file")
def read_file(task_id: str, path: str = Query(..., description="relative path under task dir, e.g. parsed/xxx.md")):
    base = task_dir(task_id)
    p = (base / path).resolve()
    # 安全：限制必须在 task_dir 内
    if not str(p).startswith(str(base.resolve())):
        raise HTTPException(400, "invalid path")
    if not p.exists() or not p.is_file():
        raise HTTPException(404, "file not found")
    return {"task_id": task_id, "path": path, "content": p.read_text(encoding="utf-8", errors="ignore")}
