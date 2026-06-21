"""Outfit ORM model — aligns with CONTEXT.md glossary.

An Outfit is a named, reusable set of ClothingItems with an Occasion and
Season tags. Default private (see ADR-0002). `item_ids` is a JSON list of
ClothingItem.id strings rather than a join table because:
  - the count per outfit is small (typically 3–8 items);
  - we never need to query "all outfits containing item X" at the DB level
    (the recommender works from the wardrobe side);
  - JSON keeps migrations simple for MVP.

Visibility (`is_public` + `published_at`) is toggled by issue 12.1's
publish / unpublish endpoints and feeds the plaza browse in issue 13.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import String, DateTime, Boolean, ForeignKey, Index, JSON
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Outfit(Base):
    __tablename__ = "outfits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)

    # JSON list of ClothingItem.id. May include stale ids (e.g. an item
    # the user later soft-deleted) — UI filters those out at render time.
    item_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # Occasion is free-text. The 5 fixed values (上班/休闲/正式/运动/约会)
    # are convention, not enum — the UI suggests them but a user can save
    # anything. Custom values surface in the per-user "我的场合" quick list.
    occasion: Mapped[str] = mapped_column(String(64), nullable=False)

    # JSON list of Season values (spring/summer/autumn/winter). At least one
    # required at create / update time — server-side check.
    seasons: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # Reserved for issue 12. Toggling lives there; the field is here so the
    # schema is portable and the listing endpoint can shape it now.
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Issue 12.1: timestamp of the first publish. Set when is_public flips
    # False→True (via POST /outfits/{id}/publish); preserved across
    # subsequent publishes so the plaza feed order is stable
    # (unpublish→republish does NOT bump the outfit to the top). Cleared
    # to None on unpublish; the next publish sets a fresh value. Indexed
    # so issue 13's plaza list can sort efficiently.
    published_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )
    # Soft-delete (consistent with ClothingItem). Outfits referenced by a
    # future WearRecord are kept as id references — see ADR-0001.
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_outfits_user_created", "user_id", "created_at"),
        Index("ix_outfits_user_occasion", "user_id", "occasion"),
        # Issue 12.1: feeds the plaza browse (issue 13) — ORDER BY
        # published_at DESC for `is_public = True` outfits.
        Index("ix_outfits_public_published", "is_public", "published_at"),
    )

    def __repr__(self) -> str:
        return f"<Outfit id={self.id} user={self.user_id} name={self.name!r}>"