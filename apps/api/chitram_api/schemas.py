"""Request models for the HTTP API."""
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class EditorPatch(BaseModel):
    model_config = {"extra": "allow"}


class SplitRequest(BaseModel):
    t: float = 0


class CaptionCreate(BaseModel):
    text: str = "new caption"
    start: float = 0
    end: float = 1


class PacingPatch(BaseModel):
    max_pause: Optional[float] = None
    remove_retakes: Optional[bool] = None
    pause_threshold: Optional[float] = None


class ExportRequest(BaseModel):
    captions: Literal["burned", "srt"] = "burned"
    script: Optional[Literal["romanized", "devanagari"]] = None


class ErrorBody(BaseModel):
    error: dict[str, Any] = Field(default_factory=dict)
