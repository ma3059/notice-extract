from fastapi import APIRouter, UploadFile, File, BackgroundTasks
from typing import List
import uuid

from backend.app.services.task_service import create_task
from backend.app.services.storage_service import save_uploads
from backend.app.pipelines.parse_pipeline import run_parse
from backend.app.schemas.parse import ParseResponse

router = APIRouter()


@router.post("/parse", response_model=ParseResponse)
async def parse(
    background_tasks: BackgroundTasks,
    notice: UploadFile = File(...),
    attachments: List[UploadFile] = File(default_factory=list),
):
    task_id = f"task_{uuid.uuid4().hex[:12]}"
    create_task(task_id)
    saved = await save_uploads(task_id, notice, attachments)

    # 立即返回 task_id，后台异步执行解析
    background_tasks.add_task(run_parse, task_id)

    return ParseResponse(
        task_id=task_id,
        status="parsing",
        files=saved,
        message="parse task accepted",
    )