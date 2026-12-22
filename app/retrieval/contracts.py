from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")]


class Filters(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    category: Label | None = None
    source: Label | None = None
    top_k: int = Field(default=3, ge=1, le=5)


class Document(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    source: Label
    category: Label
    media_type: Literal["text/plain", "text/markdown"]
    content: str = Field(min_length=1, max_length=32000, pattern=r"^[^\x00]+$")

    @field_validator("content")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Empty document")
        return value


class Receipt(BaseModel):
    document_id: UUID
    sha256: str
    chunks: int


class Citation(BaseModel):
    document_id: UUID
    source: str
    category: str
    sha256: str
    encoder: str
    start_offset: int
    end_offset: int
    quote: str
    score: float
