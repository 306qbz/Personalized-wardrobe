"""WeatherAlert ORM model (issue 10).

A row is created when a user's location experiences a temperature swing
of at least 8°C in either direction (vs. their last pushed temperature).
The orchestrator (10.2) decides when to create one; 10.3 fills in the
attached candidate. The message is plain text so the inbox view can
render it without re-running the recommender.

`candidate_json` is a serialized `RecommendCandidate` dict, or null when
the wardrobe was insufficient (issue 07's `insufficient_wardrobe=true`).
We embed the candidate inline (not as a separate table) because:
  - it's read-only once written (alerts are immutable per ADR-0001's
    "honest data" rationale);
  - the inbox view needs the full candidate breakdown on the first read,
    no join;
  - the count is small (1 per day per user per direction max).

`read_at` is set by `POST /me/inbox/{id}/read` (10.4). It's nullable
because a fresh alert is unread by definition.
"""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class WeatherAlert(Base):
    __tablename__ = "weather_alerts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"),
        index=True, nullable=False,
    )

    # "cold_drop" (temp dropped ≥ 8°C) or "heat_spike" (temp rose ≥ 8°C).
    # We use a free-text column rather than an enum because the
    # orchestrator writes a fixed 2-value set, and a future direction
    # (e.g. "frost_warning") would only require a new string — no
    # migration to widen an enum.
    direction: Mapped[str] = mapped_column(String(16), nullable=False)

    # Temperatures in °C. `temp_at_push` is the user's "last seen"
    # baseline (the temp from the previous alert, or the first
    # observed temp for new users). `temp_now` is the current reading.
    temp_at_push: Mapped[float] = mapped_column(Float, nullable=False)
    temp_now: Mapped[float] = mapped_column(Float, nullable=False)

    # Signed delta in °C. `delta = temp_now - temp_at_push`. A cold drop
    # has a negative value (e.g. -10.0 means dropped 10°C). The inbox
    # view displays abs(delta); the sign is implicit in `direction`.
    delta: Mapped[float] = mapped_column(Float, nullable=False)

    # Pre-rendered message (≤ 60 chars by spec, no health advice).
    # Stored verbatim so the inbox doesn't re-derive it from
    # direction+delta at render time (and so a future "rewrite"
    # won't shift copy in old alerts).
    message: Mapped[str] = mapped_column(String(120), nullable=False)

    # Serialized RecommendCandidate dict, or null. See module docstring
    # for why we embed rather than reference.
    candidate_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    read_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        # The hot path is "latest alert for user X" + "any alert today
        # for user X + direction Y" (for the 10.2 rate-limit check).
        # Both are served by (user_id, created_at) — the direction
        # filter is small after the user+time slice.
        Index("ix_weather_alerts_user_created", "user_id", "created_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<WeatherAlert id={self.id} user={self.user_id} "
            f"direction={self.direction} delta={self.delta:.1f}>"
        )
