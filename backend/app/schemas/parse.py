from pydantic import BaseModel
from typing import List, Optional

class ParseResponse(BaseModel):
    task_id: str
    status: str
    files: List[str]
    message: Optional[str] = None

