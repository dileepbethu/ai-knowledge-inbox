from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

class IngestRequest(BaseModel):
    source_type: Literal["note", "url"]
    content: str = Field(min_length=1, max_length=20000)
    title: str | None = Field(default=None, max_length=160)

    @field_validator("content", "title")
    @classmethod
    def strip_text(cls, value):
        if value is None:
            return None
        return value.strip()

    @model_validator(mode="after")
    def validate_content(self):
        if not self.content:
            raise ValueError("Content cannot be blank.")
        if self.source_type == "url" and len(self.content) > 2048:
            raise ValueError("URL must be 2048 characters or fewer.")
        return self

class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1500)
    top_k: int = Field(default=5, ge=1, le=8)

    @field_validator("question")
    @classmethod
    def strip_question(cls, value):
        if not value.strip():
            raise ValueError("Question cannot be blank.")
        return value.strip()

class Item(BaseModel):
    id: str
    title: str
    source_type: Literal["note", "url"]
    source_url: str | None = None
    created_at: str
    status: Literal["queued", "processing", "ready", "failed"]
    error: str | None = None
    chunk_count: int = 0
    preview: str = ""

class Source(BaseModel):
    citation: int
    item_id: str
    title: str
    source_type: Literal["note", "url"]
    source_url: str | None
    chunk_index: int
    snippet: str
    score: float

class QueryResponse(BaseModel):
    answer: str
    sources: list[Source]
    grounded: bool
