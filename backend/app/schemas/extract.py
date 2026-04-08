from pydantic import BaseModel
from typing import List, Optional
from backend.app.schemas.items import ItemSchema

class ExtractResponse(BaseModel):
    task_id: str
    status: str
    items: List[ItemSchema]
    message: Optional[str] = None
