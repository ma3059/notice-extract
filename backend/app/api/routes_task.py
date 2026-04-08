from fastapi import APIRouter, HTTPException
from backend.app.services.task_service import load_meta
from backend.app.schemas.task import TaskMeta

router = APIRouter()

@router.get("/task/{task_id}", response_model=TaskMeta)
def get_task(task_id: str):
    try:
        return load_meta(task_id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
