from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, field_serializer

from app.models.material import Material


MaterialKind = Literal["image", "video"]
AnalysisStatus = Literal["not_requested", "pending", "processing", "succeeded", "failed"]


class MaterialAnalysisDetails(BaseModel):
    details: str
    key_points: list[str]
    limitations: list[str]


class MaterialResponse(BaseModel):
    id: int
    title: str
    memo: str | None
    original_filename: str
    media_type: str
    media_kind: MaterialKind
    size_bytes: int
    created_at: datetime
    file_url: str
    analysis_status: AnalysisStatus
    ai_summary: str | None
    ai_details: MaterialAnalysisDetails | None
    analysis_model: str | None
    analysis_prompt_version: str | None
    analysis_started_at: datetime | None
    analysis_completed_at: datetime | None

    @field_serializer("created_at")
    def serialize_created_at(self, value: datetime) -> str:
        aware_value = value.replace(tzinfo=UTC) if value.tzinfo is None else value
        return aware_value.isoformat().replace("+00:00", "Z")

    @classmethod
    def from_material(cls, material: Material) -> "MaterialResponse":
        return cls(
            id=material.id,
            title=material.title,
            memo=material.memo,
            original_filename=material.original_filename,
            media_type=material.media_type,
            media_kind="image" if material.media_type.startswith("image/") else "video",
            size_bytes=material.size_bytes,
            created_at=material.created_at,
            file_url=f"/api/materials/{material.id}/file",
            analysis_status=material.analysis_status,
            ai_summary=material.ai_summary,
            ai_details=material.ai_details,
            analysis_model=material.analysis_model,
            analysis_prompt_version=material.analysis_prompt_version,
            analysis_started_at=material.analysis_started_at,
            analysis_completed_at=material.analysis_completed_at,
        )


class MaterialCounts(BaseModel):
    all: int
    image: int
    video: int


class MaterialListResponse(BaseModel):
    items: list[MaterialResponse]
    counts: MaterialCounts
