"""ClothingItem ORM model — aligns with CONTEXT.md glossary.

Note: `color_primary` / `color_secondary` are flat string columns rather
than a separate Color table, because Color is a value object (no identity
of its own) and we never need to query colors independently.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import String, DateTime, Integer, ForeignKey, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from .enums import ClothingCategory, ClothingStatus, ClothingSource


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ClothingItem(Base):
    __tablename__ = "clothing_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # Free-text display name (optional)
    name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    # Core fields
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    color_primary: Mapped[str] = mapped_column(String(16), nullable=False)
    color_secondary: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Multi-value fields stored as JSON arrays of strings (season values or tag strings).
    seasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # 1 = thin, 2 = medium, 3 = thick. CONTEXT.md uses this directly.
    thickness: Mapped[int] = mapped_column(Integer, default=2, nullable=False)

    # Image: stored reference (relative URL on the local FS for MVP).
    image_url: Mapped[str] = mapped_column(String(512), nullable=False)
    # SHA-256 hex of the image bytes — used to dedupe within a user's wardrobe
    # (acceptance criterion: "same image twice should not create two items").
    image_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    status: Mapped[str] = mapped_column(
        String(16), default=ClothingStatus.CONFIRMED.value, nullable=False
    )
    source: Mapped[str] = mapped_column(
        String(16), default=ClothingSource.MANUAL.value, nullable=False
    )

    # Raw CV provider response (or {"error": "..."} on failure). Persisted so
    # the suggestion fields can be re-derived / re-calibrated against the
    # user's eventual confirmation, and so we can audit provider behaviour.
    # Issue 03 (CV integration).
    cv_raw_response: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
    # Soft-delete: keep row around so WearRecord item-id references still resolve.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_clothing_items_user_status", "user_id", "status"),
        Index("ix_clothing_items_user_category", "user_id", "category"),
    )

    def __repr__(self) -> str:
        return f"<ClothingItem id={self.id} user={self.user_id} cat={self.category}>"
