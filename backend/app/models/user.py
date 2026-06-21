"""User ORM model."""
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )

    # Issue 10: weather-alert preferences + last-known location.
    # `weather_alert_enabled` defaults to True so users opt out, not in
    # (less friction, matches the spec's "MVP 默认开启").
    # `last_known_lat/lon` are written by the recommend() orchestrator
    # whenever the user sends a location — these feed the weather check
    # in 10.2 (we have no other source of "where the user is").
    weather_alert_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    last_known_lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_known_lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Issue 10.2: temperature baseline for the weather check. On the
    # first call, we set this to the current temperature without
    # creating an alert ("先观察"); on subsequent calls, this only
    # advances when an alert is created (so a slow drift eventually
    # crosses the 8°C threshold but doesn't generate a stream of
    # alerts on a hot afternoon).
    last_temp_baseline: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email}>"
