"""OutfitCopy ORM model (issue 12.1, written by issue 13).

Records every "复制这套搭配" event from the plaza. One row per copy —
no unique constraint, because the same user could legitimately re-copy
an outfit (issue 13's rate-limiter decides whether to block that).

Schema decisions:
- `source_outfit_id` ONDELETE CASCADE: if the source outfit is ever
  hard-deleted, copies drop with it. ADR-0001 covers the soft-delete
  case (the outfit row stays; this CASCADE only fires on a real DROP).
- No unique on (source_outfit_id, copier_user_id): the same user can
  copy the same outfit more than once (rate-limited by issue 13).
- Composite index on (source_outfit_id, copied_at): supports the
  COUNT(*) query in GET /outfits/{id}/copy-count (issue 12.1) and any
  future per-user history view in issue 13.

The table is created by `Base.metadata.create_all`; `Outfit.is_public`
and `Outfit.published_at` are added by the same boot path.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class OutfitCopy(Base):
    __tablename__ = "outfit_copies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_outfit_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("outfits.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    copier_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    copied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    # Used for `(source_outfit_id, copied_at)` GROUP BY scans in the
    # copy-count endpoint and any future "copiers per day" stat.
    # Issue 13's COPY row write path uses the (source_outfit_id) alone
    # index for the rate-limit check; the composite is for analytics.
    __table_args__ = (
        Index("ix_outfit_copies_source_time", "source_outfit_id", "copied_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<OutfitCopy id={self.id} "
            f"source={self.source_outfit_id} copier={self.copier_user_id}>"
        )