"""Pydantic schemas for the inbox + settings endpoints (issue 10, 14.1).

These are thin request/response shapes — the alert models themselves
live in `app/models/weather_alert.py` and `app/models/outfit_copy_alert.py`
and are shaped for the response by the `*Public` schemas below.

`candidate_json` on `WeatherAlertPublic` is typed as `Optional[dict]`
rather than as `Optional[RecommendCandidate]` because:
  - the candidate is read-only here (created by the orchestrator, not
    re-validated by the inbox endpoint);
  - the shape evolves with the recommender; a re-validated Pydantic
    model would force a migration on every score-axis change;
  - the inbox view consumes it through `RecommendCandidateView.vue`,
    which already type-checks via the frontend's `RecommendCandidate`
    interface (the orchestrator writes the same shape).

Inbox polymorphism (issue 14.1):
  - The response carries a single `alerts` list whose items are a
    tagged union of `WeatherAlertPublic` (type="weather") and
    `OutfitCopyAlertPublic` (type="outfit_copy"). The discriminator
    is the literal `type` field on each schema; Pydantic v2 picks the
    right concrete type when serialising from a row.
  - Adding `type: Literal["weather"] = "weather"` to
    `WeatherAlertPublic` is backward-compatible — the field defaults
    to `"weather"` so existing 10.x callers get the value without
    any client change.
"""
from datetime import datetime
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field


class WeatherAlertPublic(BaseModel):
    type: Literal["weather"] = "weather"
    id: str
    direction: str  # "cold_drop" | "heat_spike"
    temp_at_push: float
    temp_now: float
    delta: float
    message: str
    candidate_json: Optional[dict] = None
    created_at: datetime
    read_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class OutfitCopyAlertPublic(BaseModel):
    """A "your outfit was copied" notification (issue 14.1).

    Embedded `source_outfit_name` is the name at copy time — see
    `app/models/outfit_copy_alert.py` module docstring for the
    "snapshot, not live join" rationale.

    `copier_user_id` is included for the analytics side; the inbox
    UI does NOT render the copier's identity (privacy stance — the
    only cross-user signal the alert exposes is the item count).
    """

    type: Literal["outfit_copy"] = "outfit_copy"
    id: str
    source_outfit_id: str
    copier_user_id: str
    source_outfit_name: str
    item_count: int
    created_at: datetime
    read_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# Tagged union — `InboxResponse.alerts` is `list[InboxItem]`. Pydantic
# uses the `type` field to pick the right concrete type when reading
# from an ORM row. `Annotated[..., Field(discriminator="type")]` is
# the v2 idiom: the discriminator lives on the union itself, NOT on
# the outer `list[...]` (Pydantic raises on the latter — `list` is
# not a valid discriminated-union variant).
InboxItem = Annotated[
    Union[WeatherAlertPublic, OutfitCopyAlertPublic],
    Field(discriminator="type"),
]


class InboxResponse(BaseModel):
    alerts: list[InboxItem]
    unread_count: int


class SettingsUpdate(BaseModel):
    weather_alert_enabled: Optional[bool] = None


class SettingsPublic(BaseModel):
    weather_alert_enabled: bool

    model_config = {"from_attributes": True}