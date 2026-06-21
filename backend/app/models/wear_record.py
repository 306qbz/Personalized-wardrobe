"""WearRecord ORM model — aligns with CONTEXT.md glossary.

A `WearRecord` records that on a given day the user wore a given `Outfit`.
We deliberately do not allow a record to point directly at `ClothingItem`
(ADR-0001): the user must first group the day's items into an Outfit (a
single-item Outfit is fine), then log a wear.

`date` is a calendar day (not a timestamp) — "today" and "yesterday" are
how the user thinks about their wear history. We store it as `Date` (no
timezone) and validate that the client-supplied date isn't in the future
or unreasonably far in the past.

A `WearRecord` is immutable by design: there's no PATCH or DELETE
endpoint. If a user logs the wrong day, they add a corrected record and
the UI shows the most recent one; if a user deletes the underlying
outfit, the wear record stays (with a soft-deleted placeholder in the
history view) so analytics / "距上次穿 N 天" don't lose data.
"""
from datetime import date as date_cls, datetime, timezone
from typing import Optional

from sqlalchemy import Date, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WearRecord(Base):
    __tablename__ = "wear_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )

    # FK is not declared with ondelete=CASCADE because wear history must
    # survive outfit deletion (ADR-0001). The outfit_id stays as a
    # reference even after the outfit is soft-deleted.
    outfit_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("outfits.id"), index=True, nullable=False
    )

    # The day the outfit was worn. Calendar day, no timezone.
    date: Mapped[date_cls] = mapped_column(Date, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    __table_args__ = (
        # Most common query: "list this user's records in [from, to] desc".
        Index("ix_wear_records_user_date", "user_id", "date"),
    )

    def __repr__(self) -> str:
        return f"<WearRecord id={self.id} user={self.user_id} outfit={self.outfit_id} date={self.date}>"
