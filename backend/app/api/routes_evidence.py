from fastapi import APIRouter, HTTPException, Query
from backend.app.core.paths import task_dir
from backend.app.services.evidence_service import get_field_evidence

router = APIRouter()

@router.get("/task/{task_id}/evidence")
def evidence(task_id: str, item_index: int = Query(...), field: str = Query(...)):
    base = task_dir(task_id)
    if not base.exists():
        raise HTTPException(404, "task not found")
    try:
        return get_field_evidence(base, item_index=item_index, field=field)
    except FileNotFoundError:
        raise HTTPException(404, "response.json not found, run extract first")
    except IndexError as e:
        raise HTTPException(400, str(e))
