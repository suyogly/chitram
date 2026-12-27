"""Request and response models for the HTTP API.

These models are the single source of truth for the API contract: FastAPI turns
them into the OpenAPI document, and the web app's TypeScript types are generated
from that document (`npm run gen:api` in apps/web).
"""
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Script = Literal["romanized", "devanagari"]
Aspect = Literal["9:16", "4:5", "16:9"]
Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]
Seconds = Annotated[float, Field(ge=0, le=24 * 3600, allow_inf_nan=False)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ requests
class CaptionStylePatch(Strict):
    preset: Optional[Literal["karaoke", "word", "plain"]] = None
    scope: Optional[Literal["all", "this"]] = None
    supporting_font: Optional[str] = Field(default=None, min_length=1, max_length=80)
    supporting_color: Optional[Color] = None
    spoken_font: Optional[str] = Field(default=None, min_length=1, max_length=80)
    spoken_color: Optional[Color] = None
    size_px: Optional[float] = Field(default=None, ge=8, le=200, allow_inf_nan=False)
    spacing_em: Optional[float] = Field(default=None, ge=-0.5, le=0.5, allow_inf_nan=False)
    transition_phase: Optional[Literal["in", "hold", "out"]] = None
    transition_unit: Optional[Literal["line", "word", "letter"]] = None
    words_per_caption: Optional[Literal["2", "3", "3-4", "4", "5"]] = None
    position: Optional[Literal[
        "top-left", "top-center", "top-right",
        "middle-left", "middle-center", "middle-right",
        "bottom-left", "bottom-center", "bottom-right", "dragged"]] = None
    caption_x: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    caption_y: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    # caption box width as % of the frame width; 0 = auto (one line, approved look)
    caption_width: Optional[float] = Field(default=None, ge=0, le=100, allow_inf_nan=False)


class FormatPatch(Strict):
    aspect: Optional[Aspect] = None
    keep_face_centered: Optional[bool] = None
    pan_x: Optional[float] = Field(default=None, ge=-2000, le=2000, allow_inf_nan=False)
    zoom: Optional[float] = Field(default=None, ge=50, le=200, allow_inf_nan=False)


class PacingPatch(Strict):
    max_pause: Optional[float] = Field(default=None, ge=0.1, le=10, allow_inf_nan=False)
    remove_retakes: Optional[bool] = None
    pause_threshold: Optional[float] = Field(default=None, ge=0.1, le=60, allow_inf_nan=False)


class CaptionPatch(Strict):
    id: str = Field(min_length=1, max_length=64)
    group: Optional[int] = Field(default=None, ge=0)
    start: Seconds
    end: Seconds
    text: str = Field(max_length=2000)
    words: Optional[list[str]] = Field(default=None, max_length=500)
    word_starts: Optional[list[Seconds]] = Field(default=None, max_length=500)
    visible: Optional[bool] = None
    token_indices: Optional[list[int]] = Field(default=None, max_length=500)
    displayed_words: Optional[int] = Field(default=None, ge=0)


class ClipPatch(Strict):
    id: str = Field(min_length=1, max_length=64)
    start: Seconds
    end: Seconds


class EditorPatch(Strict):
    """Partial editor state. Unknown fields are rejected with 422."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    script: Optional[Script] = None
    style: Optional[CaptionStylePatch] = None
    caption_overrides: Optional[dict[str, CaptionStylePatch]] = None
    format: Optional[FormatPatch] = None
    pacing: Optional[PacingPatch] = None
    captions: Optional[dict[Script, list[CaptionPatch]]] = None
    clips: Optional[list[ClipPatch]] = Field(default=None, max_length=10000)
    splits: Optional[list[Seconds]] = Field(default=None, max_length=10000)
    hidden_cuts: Optional[list[int]] = Field(default=None, max_length=10000)
    selected_cut: Optional[int] = Field(default=None, ge=0)
    playhead: Optional[Seconds] = None
    # Timeline extras kept by the editor: markers, in/out points, loop, snapping,
    # track view options and the external audio clip placement. Stored as-is.
    timeline: Optional[dict[str, Any]] = None


class SplitRequest(Strict):
    t: Seconds = 0


class CaptionCreate(Strict):
    text: str = Field(default="new caption", max_length=2000)
    start: Seconds = 0
    end: Seconds = 1


class ExportRequest(Strict):
    captions: Literal["burned", "srt"] = "burned"
    script: Optional[Script] = None


# ------------------------------------------------------------------ responses
class QueueInfo(BaseModel):
    id: str
    status: str
    attempts: int
    position: Optional[int] = None


class JobStatus(BaseModel):
    stage: str
    ready: bool
    error: Optional[str] = None
    steps: list[str]
    processing: bool
    queue: Optional[QueueInfo] = None


class ProjectCard(BaseModel):
    id: str
    name: str
    duration: float
    aspect: str
    script: str
    script_label: str
    edited: str
    updated_at: Optional[str] = None
    ready: bool
    status: JobStatus
    preview_caption: str
    spoken_word: str
    has_thumb: bool
    source_aspect: Optional[str] = None


class ProjectList(BaseModel):
    tenant: str
    projects: list[ProjectCard]
    count: int


class SeedResult(BaseModel):
    projects: list[ProjectCard]


class ProcessStarted(BaseModel):
    started: bool
    job: str
    queue_job: str
    queue_status: str


class CaptionStyle(BaseModel):
    model_config = ConfigDict(extra="allow")
    preset: str
    scope: str
    supporting_font: str
    supporting_color: str
    spoken_font: str
    spoken_color: str
    size_px: float
    spacing_em: float
    transition_phase: str
    transition_unit: str
    words_per_caption: str
    position: str
    caption_x: float
    caption_y: float


class FormatState(BaseModel):
    model_config = ConfigDict(extra="allow")
    aspect: str
    keep_face_centered: bool
    pan_x: float
    zoom: float


class PacingState(BaseModel):
    model_config = ConfigDict(extra="allow")
    max_pause: float
    remove_retakes: bool
    pause_threshold: float


class Caption(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str
    group: int
    start: float
    end: float
    text: str
    words: list[str]
    word_starts: list[float]
    visible: bool = True
    token_indices: Optional[list[int]] = None


class Clip(BaseModel):
    id: str
    start: float
    end: float


class EditorState(BaseModel):
    model_config = ConfigDict(extra="allow")
    job_id: str
    name: str
    script: str
    style: CaptionStyle
    caption_overrides: dict[str, dict[str, Any]] = Field(default_factory=dict)
    format: FormatState
    pacing: PacingState
    captions: dict[str, list[Caption]]
    clips: list[Clip]
    splits: list[float] = Field(default_factory=list)
    hidden_cuts: list[int] = Field(default_factory=list)
    selected_cut: Optional[int] = None
    playhead: float = 0
    updated_at: Optional[str] = None
    history: Optional[list[Any]] = None
    future: Optional[list[Any]] = None
    status: Optional[JobStatus] = None
    restored_cuts: Optional[list[int]] = None
    rebuild_error: Optional[str] = None


class CutItem(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: int
    kind: str
    label: str
    source_start: float
    source_end: float
    duration: float
    kept_air: float
    words: str
    reasons: list[str] = Field(default_factory=list)
    word_indices: list[int] = Field(default_factory=list)
    active: bool


class KeepRange(BaseModel):
    model_config = ConfigDict(extra="allow")
    new_start: float
    new_end: float
    source_start: float
    source_end: float


class CutsInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    cuts: list[CutItem]
    saved_time: float
    source_duration: float
    kept_duration: float
    keep_ranges: list[KeepRange]
    pause_log: list[Any] = Field(default_factory=list)


class Probe(BaseModel):
    width: int
    height: int
    duration: float
    source_aspect: Optional[str] = None


class Thumb(BaseModel):
    t: float
    file: str


class Waveform(BaseModel):
    buckets: int
    peaks: list[float]


class FaceInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    x: float
    y: float
    found: bool
    locked: Optional[bool] = None
    median_face_cx: Optional[float] = None
    crop_x: Optional[int] = None
    detector: Optional[str] = None
    fallback: Optional[str] = None


class MediaLinks(BaseModel):
    preview: str
    thumb: str


class EditorDefaults(BaseModel):
    style: CaptionStyle
    format: FormatState
    pacing: PacingState


class EditorPayload(BaseModel):
    project: ProjectCard
    state: EditorState
    probe: Probe
    cuts: CutsInfo
    thumbs: list[Thumb]
    waveform: Waveform
    face: FaceInfo
    media: MediaLinks
    defaults: EditorDefaults
    status: JobStatus


class ExportResult(BaseModel):
    kind: Literal["mp4", "srt"]
    filename: str
    download: str
    script: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    aspect: Optional[str] = None
    groups: Optional[int] = None
    srt: Optional[str] = None
    path: Optional[str] = None
    audio: Optional[dict[str, Any]] = None


class Health(BaseModel):
    ok: bool
    doctor: dict[str, Any]


class Ready(BaseModel):
    ok: bool
    checks: dict[str, Any]
    workers: int
    queue: dict[str, int]


class QueueStats(BaseModel):
    counts: dict[str, int]
    workers: list[dict[str, Any]]


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: Optional[str] = None
    details: Optional[list[dict[str, Any]]] = None


class ErrorBody(BaseModel):
    error: ErrorDetail
