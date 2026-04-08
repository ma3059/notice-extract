from pydantic import BaseModel, Field
from typing import Literal, Optional, Dict, Any

TaskStatus = Literal[
    "created",
    "parsing",
    "parsed",
    "extracting",
    "extracted",
    "failed",
]

class TaskMeta(BaseModel):
    task_id: str
    status: TaskStatus = "created"
    created_at: str
    updated_at: str
    detail: Optional[Dict[str, Any]] = Field(default_factory=dict)