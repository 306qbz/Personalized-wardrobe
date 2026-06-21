"""Test seed router (issue 10.3 E2E seam).

Exposes a single `POST /test/seed-alert` endpoint that inserts a
`WeatherAlert` row directly for the calling user. The E2E uses this
to set up the "alert already exists, click into the candidate
detail" flow without needing to fake a temperature swing in the
mock weather provider (which is read once at process start and
cached for 15 min — neither is amenable to mid-test mutation).

**This router is mounted only when `ALLOW_TEST_SEED=1` is set in
the environment.** Production / staging never see the endpoint at
all (the `include_router` call in `app.main` is wrapped in an env
check). The endpoint also requires the same authenticated session
as the rest of the API — a logged-in user can only seed alerts for
themselves, and a logged-out request gets the standard 401 from
the auth dependency.

Mounted at the top level (not under `/me`) because the test
fixture is a single global endpoint with a single shape — no
nested collection, no per-user path segments.
"""
import os
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import User, WeatherAlert


router = APIRouter(prefix="/test", tags=["test"])


class SeedAlertIn(BaseModel):
    """Body for the test seed endpoint. All fields are required
    except `candidate_json` (a seeded alert can be "no candidate
    attached", which is one of the cases the E2E exercises)."""

    direction: str = Field(pattern=r"^(cold_drop|heat_spike)$")
    temp_at_push: float
    temp_now: float
    delta: float
    message: str = Field(min_length=1, max_length=60)
    candidate_json: Optional[dict] = None


class SeedAlertOut(BaseModel):
    id: str
    direction: str
    temp_at_push: float
    temp_now: float
    delta: float
    message: str
    candidate_json: Optional[dict] = None
    created_at: datetime
    read_at: Optional[datetime] = None


@router.post("/seed-alert", response_model=SeedAlertOut)
def seed_alert(
    payload: SeedAlertIn,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SeedAlertOut:
    """Insert a `WeatherAlert` row for the current user. Returns the
    public-shaped response so the E2E can assert on the same JSON
    shape the real `/me/inbox` returns."""
    row = WeatherAlert(
        id=str(uuid.uuid4()),
        user_id=current.id,
        direction=payload.direction,
        temp_at_push=payload.temp_at_push,
        temp_now=payload.temp_now,
        delta=payload.delta,
        message=payload.message,
        candidate_json=payload.candidate_json,
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return SeedAlertOut(
        id=row.id,
        direction=row.direction,
        temp_at_push=row.temp_at_push,
        temp_now=row.temp_now,
        delta=row.delta,
        message=row.message,
        candidate_json=row.candidate_json,
        created_at=row.created_at,
        read_at=row.read_at,
    )


def is_test_seed_enabled() -> bool:
    """Module-level predicate checked in `app.main` to decide whether
    to mount the test seed router. Kept in this file (not `config`)
    so the test seam lives next to the endpoint it exposes."""
    return os.environ.get("ALLOW_TEST_SEED", "").strip() in ("1", "true", "yes")
