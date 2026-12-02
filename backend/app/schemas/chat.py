from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10_000)
    conversation_id: UUID | None = None

    @field_validator("message", mode="before")
    @classmethod
    def strip_message(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class SourceReference(BaseModel):
    type: str = "source"
    source_id: str | None = None
    filename: str | None = None
    page: int | str | None = None
    note_id: str | None = None
    title: str | None = None
    score: float | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceReference]
    conversation_id: UUID | None = None
