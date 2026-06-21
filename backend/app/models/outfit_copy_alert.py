"""OutfitCopyAlert ORM model (issue 14.1).

A row is created when a published outfit gets copied by a user other
than the outfit's owner. The alert is delivered to the **owner** via
their inbox (issue 14.2 + the existing `WeatherAlert` reader endpoint
in `app/routers/inbox.py`), letting the author see "我的搭配《xxx》
被复制了 N 件" without having to open the plaza themselves.

Schema decisions:
- `recipient_user_id` (not `user_id`) — the inbox delivers to *the
  outfit owner*, not the copier. Naming `user_id` would be ambiguous
  in a polymorphic-inbox world; `recipient` is symmetric with the
  copier field below.
- `source_outfit_id` is NOT a foreign key to `outfits.id`. The source
  author can unpublish / soft-delete the outfit after the copy event;
  the alert row must remain readable (we embed `source_outfit_name`
  for exactly this reason — see ADR-style rationale below).
- `source_outfit_name` is **embedded at write time**, not lazy-joined.
  Two reasons:
    1. The inbox renders the alert without a join (the list endpoint
       fetches both tables independently and merges in Python).
    2. After the source author renames the outfit, the alert still
       shows the name the copier saw at copy time — same "snapshot"
       semantic as `copy_image_bytes` (issue 13.1).
- `copier_user_id` IS a FK to `users.id` with CASCADE — if a user is
  hard-deleted, their copy events drop too (the analytics side has no
  use for orphan copier ids). The alert currently doesn't render the
  copier identity (only the count) — the FK is for future analysis.
- `item_count` is denormalised onto the row. The inbox renders
  "{N} 件" inline; doing a `COUNT(*) GROUP BY` per alert would be
  N+1 against the list view.
- `(recipient_user_id, created_at)` is the hot index: the inbox list
  query is `WHERE recipient_user_id = :me ORDER BY created_at DESC`.
- `source_outfit_id` is a secondary index for a future "who copied my
  outfit X" view (not in MVP).

Read state (`read_at`) mirrors `WeatherAlert` (issue 10.4). The same
`POST /me/inbox/{id}/read?type=...` endpoint dispatches to this
table.

The model is registered in `app/models/__init__.py`; the table is
created by `Base.metadata.create_all` on app boot.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class OutfitCopyAlert(Base):
    __tablename__ = "outfit_copy_alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    recipient_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    # No FK to outfits (see module docstring — the source outfit can be
    # un-published / soft-deleted after the copy, and the alert must
    # remain readable for the inbox).
    source_outfit_id: Mapped[str] = mapped_column(String(36), nullable=False)
    copier_user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_outfit_name: Mapped[str] = mapped_column(
        String(120), nullable=False
    )
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        # Hot path: "list my recent copy alerts newest first".
        Index(
            "ix_outfit_copy_alerts_recipient_created",
            "recipient_user_id",
            "created_at",
        ),
        # Secondary: "who copied my outfit X" — not used in 14.1 but
        # cheap to add now and saves a migration when the analytics
        # side asks for it.
        Index("ix_outfit_copy_alerts_source", "source_outfit_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<OutfitCopyAlert id={self.id} "
            f"recipient={self.recipient_user_id} "
            f"source={self.source_outfit_id} "
            f"copier={self.copier_user_id}>"
        )