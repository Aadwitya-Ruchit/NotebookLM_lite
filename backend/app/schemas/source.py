from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SourceResponse(BaseModel):
    id: UUID
    notebook_id: UUID
    filename: str
    file_size: int
    file_type: str
    status: str
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SourceStatusUpdate(BaseModel):
    status: Literal["PENDING", "PROCESSING", "COMPLETED", "FAILED"]
    error_message: str | None = None
