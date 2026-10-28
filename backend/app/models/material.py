from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.user import utc_now

if TYPE_CHECKING:
    from app.models.user import User


class Material(Base):
    __tablename__ = "materials"
    __table_args__ = (
        CheckConstraint(
            "media_type IN ('image/png', 'image/jpeg', 'video/mp4')",
            name="ck_materials_media_type",
        ),
        CheckConstraint("size_bytes > 0", name="ck_materials_size_positive"),
        CheckConstraint(
            "analysis_status IN ('not_requested', 'pending', 'processing', 'succeeded', 'failed')",
            name="ck_materials_analysis_status",
        ),
        Index("ix_materials_user_created", "user_id", "created_at", "id"),
        Index(
            "ix_materials_analysis_queue",
            "analysis_status",
            "analysis_next_retry_at",
            "analysis_lease_expires_at",
            "id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    memo: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    analysis_status: Mapped[str] = mapped_column(
        String(20), default="not_requested", server_default="not_requested", nullable=False
    )
    ai_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ai_details: Mapped[dict[str, object] | None] = mapped_column(JSON, nullable=True)
    analysis_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    analysis_prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    analysis_attempts: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", nullable=False
    )
    analysis_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    analysis_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    analysis_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    analysis_next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    analysis_lease_token: Mapped[str | None] = mapped_column(String(36), nullable=True)
    analysis_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped["User"] = relationship(back_populates="materials")
