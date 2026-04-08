from fastapi import APIRouter, Query, BackgroundTasks
from backend.app.pipelines.extract_pipeline import run_extract

router = APIRouter()


@router.post("/extract/{task_id}")
async def extract(
    task_id: str,
    background_tasks: BackgroundTasks,
    force: bool = Query(False, description="Force rerun even if cached result exists"),
):
    # 立即返回，后台异步执行抽取
    background_tasks.add_task(run_extract, task_id, force)

    return {
        "task_id": task_id,
        "status": "extracting",
        "message": "extract task accepted",
    }