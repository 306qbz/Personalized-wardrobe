"""Inbox + settings router (issue 10, 14.1).

Endpoints
---------
GET  /me/inbox
    Returns the user's recent alerts (weather + outfit-copy) + unread
    count. On each call we *also* run the weather check (10.2): if
    the user has a `last_known_lat/lon` and the temperature swing
    crosses the 8°C threshold, we may create a new weather alert.
    Outfit-copy alerts are written by `copy_plaza_outfit` (issue
    13.1 + 14.1) — the inbox just reads them. Both kinds are merged
    into a single `alerts` list sorted by `created_at DESC`, with a
    `type` discriminator on each row so the client can render them
    polymorphically.

GET  /me/inbox/{alert_id}
    Returns a single alert — used by the inbox → "查看推荐" deep
    link (issue 10.3) so the candidate view can hydrate from the
    stored `candidate_json` without re-running the recommender.
    404 if the alert is not the caller's (cross-tenant access
    protection — same shape as the inbox list, which only returns
    the caller's rows). **14.1 scope:** weather-only. The outfit-copy
    deep-link is a future hook (alerts don't currently open to a
    dedicated detail page — they jump to the source outfit detail
    via `source_outfit_id`).

PATCH /me/settings
    Updates the user's `weather_alert_enabled` flag. The only setting
    in MVP; the schema is `BaseModel` with all fields optional so a
    future setting (e.g. `quiet_hours_start`) can be added without
    versioning.

POST /me/inbox/{alert_id}/read?type=weather|copy
    Marks an alert as read (issue 10.4, extended in 14.1). Writes
    `read_at` on the first call; idempotent thereafter (the original
    `read_at` is not overwritten). The `type` query param is required
    — we don't infer it from a UUID prefix because the two alert
    tables are unrelated (different shapes, different consumers).
    404 if no such alert for the caller (cross-tenant access).
    Returns the updated alert so the client can splice it into the
    local list without a refetch.

The `/me/*` prefix matches the auth router's `/me` style; we mount this
router at `/me` in `main.py` so the public paths are `GET /me/inbox`,
`PATCH /me/settings`, etc. We deliberately don't reuse the `/auth` tag
because the auth concern is identity, not the user's data.
"""
import logging
import uuid
from datetime import date as date_cls, datetime, time, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import OutfitCopyAlert, Season, User, WeatherAlert
from .recommendation import run_recommendation
from ..schemas.inbox import (
    InboxItem,
    InboxResponse,
    OutfitCopyAlertPublic,
    SettingsPublic,
    SettingsUpdate,
    WeatherAlertPublic,
)
from ..weather import (
    band_for_temperature,
    get_current_temperature,
    weather_provider,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/me", tags=["inbox"])


# ---------- thresholds (10.2 spec) ----------

# abs(delta) must be ≥ this for an alert. Spec value: 8°C.
ALERT_THRESHOLD_C: float = 8.0

# Max alerts per user per direction per UTC day. Spec value: 1.
DAILY_DIRECTION_LIMIT: int = 1

# How many recent alerts to return from `GET /me/inbox`. The list
# view in the inbox only renders ~10 at a time; 50 is a generous
# window that keeps the response cheap.
INBOX_PAGE_SIZE: int = 50


# ---------- candidate attachment (10.3) ----------

def _season_for(d: date_cls) -> Season:
    """Calendar season for `d`. Same heuristic as in
    `app.routers.recommendation._season_for` — duplicated here rather
    than imported to keep the inbox router's dependency on the
    recommendation router lightweight (the recommendation router is
    not in the inbox router's critical import path)."""
    m = d.month
    if m in (3, 4, 5):
        return Season.SPRING
    if m in (6, 7, 8):
        return Season.SUMMER
    if m in (9, 10, 11):
        return Season.AUTUMN
    return Season.WINTER


def _attach_candidate(
    current: User,
    db: Session,
    temp_now: float,
) -> Optional[dict]:
    """Build one candidate outfit to attach to a fresh weather alert
    (issue 10.3). Returns the serialized `RecommendCandidate` dict
    ready to be JSON-stored on the alert row, or None when the
    wardrobe can't produce a complete outfit.

    We use:
      - the user's `last_known_lat/lon` + current temperature →
        `WeatherBand` (same data the threshold check just used, so
        the band shown in the candidate detail matches the alert
        context);
      - `occasion='休闲'` per spec — the user didn't ask for this
        alert, so we pick the most generic occasion;
      - `season=<today's calendar season>` per spec (MVP simplification,
        ignoring the user's cross-season items);
      - `k=1` — we only attach one candidate.

    Failure modes (provider returns None, no eligible items, etc.)
    all return None — the alert is still created, just without a
    recommended outfit. The inbox view checks `candidate_json != null`
    to decide whether to show the "查看推荐 →" link.
    """
    try:
        band = band_for_temperature(temp_now)
    except Exception:  # noqa: BLE001
        return None

    candidates = run_recommendation(
        current,
        db,
        occasion="休闲",
        band=band,
        season=_season_for(date_cls.today()),
        target_date=date_cls.today(),
        k=1,
    )
    if not candidates:
        return None

    # `run_recommendation` returns the same Pydantic shape the HTTP
    # endpoint uses, so dumping it is symmetric with how the orchestrator
    # hands candidates to the response builder.
    return candidates[0].model_dump(mode="json")


# ---------- weather check (10.2) ----------

def _maybe_create_alert(current: User, db: Session) -> WeatherAlert | None:
    """Run the weather check and create an alert if the conditions are
    met. Returns the new alert (already committed) or None.

    Conditions:
      1. User must have `last_known_lat/lon` (set by recommend()).
      2. User must have `weather_alert_enabled=True`.
      3. Provider must return a current temperature.
      4. If user has no baseline yet, write one and return None
         (this is the "first observation" case — observe, don't push).
      5. `|delta| = temp_now - baseline` must be ≥ 8°C.
      6. No same-direction alert created today (UTC day).

    On a no-op call (small delta, or rate-limited), the baseline is
    NOT advanced. The semantic is: "the baseline is the temperature
    the *next* alert would be compared against" — so it only moves
    when an alert is actually created. This way a slow drift over
    several days eventually crosses the threshold (rather than the
    baseline tracking the drift silently and never triggering).
    """
    if not current.weather_alert_enabled:
        return None
    if current.last_known_lat is None or current.last_known_lon is None:
        return None

    temp_now = get_current_temperature(
        weather_provider(),
        current.last_known_lat,
        current.last_known_lon,
    )
    if temp_now is None:
        # Provider failed (network, timeout, bad coords). We silently
        # skip — the user's manual band path doesn't kick in here
        # because we don't have a band request, just a location. The
        # next successful call will pick up the swing.
        return None

    # First observation: record the baseline, no alert.
    if current.last_temp_baseline is None:
        current.last_temp_baseline = temp_now
        db.add(current)
        db.commit()
        return None

    baseline = current.last_temp_baseline
    delta = temp_now - baseline
    if abs(delta) < ALERT_THRESHOLD_C:
        return None

    direction = "cold_drop" if delta <= -ALERT_THRESHOLD_C else "heat_spike"

    # Rate limit: at most one alert per direction per UTC day.
    today_start = datetime.combine(date_cls.today(), time.min, tzinfo=timezone.utc)
    today_end = datetime.combine(date_cls.today(), time.max, tzinfo=timezone.utc)
    already_today = db.scalar(
        select(WeatherAlert)
        .where(
            WeatherAlert.user_id == current.id,
            WeatherAlert.direction == direction,
            WeatherAlert.created_at >= today_start,
            WeatherAlert.created_at <= today_end,
        )
    )
    if already_today is not None:
        return None

    abs_delta = abs(delta)
    if direction == "cold_drop":
        message = f"今天比上次冷 {abs_delta:.0f}°C,加件外套。"
    else:
        message = f"今天比上次热 {abs_delta:.0f}°C,减件衣服。"
    # Length cap is part of the spec (≤ 60 chars). The current template
    # produces a worst-case 30 chars ("今天比上次热 100°C,减件衣服。")
    # which is well under the cap, but we still guard so a future
    # tweak doesn't slip a long message past review.
    assert len(message) <= 60, f"weather-alert message too long: {message!r}"

    # Build the attached candidate (issue 10.3). Best-effort — if the
    # wardrobe can't produce a complete outfit, the alert is still
    # created, just without a recommended outfit. We do this *before*
    # opening the alert transaction so a candidate-build failure
    # doesn't roll back the alert row.
    candidate_json = _attach_candidate(current, db, temp_now)

    alert = WeatherAlert(
        id=str(uuid.uuid4()),
        user_id=current.id,
        direction=direction,
        temp_at_push=baseline,
        temp_now=temp_now,
        delta=delta,
        message=message,
        candidate_json=candidate_json,
    )
    db.add(alert)
    # Advance the baseline so the *next* alert is compared against
    # the temperature we just alerted on, not the original. Without
    # this, a single 9°C swing (alert) followed by another 1°C rise
    # the next day (no alert) would still leave baseline at the
    # original — and a 9°C drop the day after would compare against
    # the original, not the new "post-swing" temperature.
    current.last_temp_baseline = temp_now
    db.add(current)
    db.commit()
    db.refresh(alert)
    return alert


# ---------- GET /me/inbox ----------

@router.get("/inbox", response_model=InboxResponse)
def get_inbox(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InboxResponse:
    """Return the user's most recent alerts (weather + outfit-copy,
    newest first) + unread count. Also runs the weather check (10.2):
    if a new weather alert is created, it appears at the top of the
    list. Outfit-copy alerts are written by `copy_plaza_outfit` (13.1
    + 14.1) and are read-only here.

    The two alert types are merged in Python: each kind is fetched
    independently (capped at `INBOX_PAGE_SIZE` per kind so the worst
    case is `2 * INBOX_PAGE_SIZE` rows in memory), then the union is
    sorted by `created_at DESC` and truncated to `INBOX_PAGE_SIZE`
    total. The cap is generous enough that the truncation is rare in
    practice (a power user would need 50 unread alerts of *one* kind
    on the same day to start losing rows on the boundary).

    Each row is serialised through its concrete `*Public` schema,
    which adds a `type` discriminator — the response is a tagged
    union that the inbox view (14.2) renders polymorphically.
    """
    # 1. Run the weather check first. The check may create a new
    #    alert; doing it before the read means the new alert is
    #    naturally included in the response.
    new_alert = _maybe_create_alert(current, db)

    # 2. Read the most recent weather alerts.
    weather_rows = list(
        db.scalars(
            select(WeatherAlert)
            .where(WeatherAlert.user_id == current.id)
            .order_by(WeatherAlert.created_at.desc())
            .limit(INBOX_PAGE_SIZE)
        )
    )
    if new_alert is not None and not any(r.id == new_alert.id for r in weather_rows):
        # The check created a row but the read above (in a separate
        # statement) might not see it on some DBs/transaction
        # isolation levels. Insert it manually so the response is
        # always consistent with what the DB committed.
        weather_rows.insert(0, new_alert)
        weather_rows = weather_rows[:INBOX_PAGE_SIZE]

    # 3. Read the most recent outfit-copy alerts. Issue 14.1: written
    #    by `copy_plaza_outfit`; the inbox is read-only here.
    copy_rows = list(
        db.scalars(
            select(OutfitCopyAlert)
            .where(OutfitCopyAlert.recipient_user_id == current.id)
            .order_by(OutfitCopyAlert.created_at.desc())
            .limit(INBOX_PAGE_SIZE)
        )
    )

    # 4. Merge + sort by created_at DESC + cap at INBOX_PAGE_SIZE.
    #    Mixing ORM rows of different types into one list is fine —
    #    we sort by a column both models define, then serialise each
    #    row through its concrete schema below.
    all_rows = weather_rows + copy_rows
    all_rows.sort(key=lambda r: r.created_at, reverse=True)
    all_rows = all_rows[:INBOX_PAGE_SIZE]

    # 5. Serialise each row through the right schema. The `type`
    #    field on the response tells the client which concrete shape
    #    the item has (Pydantic's discriminator picks from the
    #    `Union[WeatherAlertPublic, OutfitCopyAlertPublic]`).
    def _to_public(row):
        if isinstance(row, WeatherAlert):
            return WeatherAlertPublic.model_validate(row)
        return OutfitCopyAlertPublic.model_validate(row)

    alerts = [_to_public(r) for r in all_rows]
    unread = sum(1 for r in all_rows if r.read_at is None)
    return InboxResponse(alerts=alerts, unread_count=unread)


# ---------- GET /me/inbox/{alert_id} ----------

@router.get(
    "/inbox/{alert_id}",
    response_model=WeatherAlertPublic,
)
def get_alert(
    alert_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WeatherAlertPublic:
    """Return a single weather alert by id. Used by the inbox deep
    link (issue 10.3) so the candidate view can hydrate the
    `candidate_json` and render the score breakdown without a second
    recommender call.

    404 if the alert is not the caller's. We deliberately don't
    distinguish "doesn't exist" from "exists but isn't yours" — both
    would be information leaks to a user probing other tenants'
    alert ids (a low-risk concern, but cheap to avoid).
    """
    row = db.scalar(
        select(WeatherAlert).where(
            WeatherAlert.id == alert_id,
            WeatherAlert.user_id == current.id,
        )
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="alert not found",
        )
    return WeatherAlertPublic.model_validate(row)


# ---------- POST /me/inbox/{alert_id}/read ----------

def _mark_alert_read(
    current: User, alert_id: str, db: Session
) -> WeatherAlert | None:
    """Mark a weather alert as read (issue 10.4). Returns the
    alert row, or None if no such alert exists for the caller.

    Idempotent: if the alert is already read, the original
    `read_at` is preserved (we don't overwrite it — that's the
    "honest data" principle from the wear-record immutability
    rationale). The first call writes `read_at`; subsequent calls
    are no-ops on the row.

    Extracted from the HTTP handler so the unit test can exercise
    the persistence / idempotency logic directly without spinning
    up FastAPI's TestClient.
    """
    row = db.scalar(
        select(WeatherAlert).where(
            WeatherAlert.id == alert_id,
            WeatherAlert.user_id == current.id,
        )
    )
    if row is None:
        return None
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _mark_copy_alert_read(
    current: User, alert_id: str, db: Session
) -> OutfitCopyAlert | None:
    """Mark an outfit-copy alert as read (issue 14.1). Same
    idempotency contract as `_mark_alert_read` — the original
    `read_at` is preserved on subsequent calls. Owner column is
    `recipient_user_id` (the source outfit's owner), not
    `user_id` (the copier).
    """
    row = db.scalar(
        select(OutfitCopyAlert).where(
            OutfitCopyAlert.id == alert_id,
            OutfitCopyAlert.recipient_user_id == current.id,
        )
    )
    if row is None:
        return None
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.post(
    "/inbox/{alert_id}/read",
    response_model=InboxItem,
)
def mark_alert_read(
    alert_id: str,
    type: str = Query(
        ...,
        pattern="^(weather|outfit_copy)$",
        description="Which alert table to look in. Required.",
    ),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InboxItem:
    """Mark an alert as read by writing `read_at` (issue 10.4,
    extended in 14.1). The 14.1 dispatch is via the `type` query
    param (required, pattern-checked) — we don't infer it from the
    alert id because the two tables are unrelated and UUIDs collide
    across them.

    Idempotent: re-calling on an already-read alert is a no-op (we
    don't overwrite the original `read_at` timestamp). The
    response is always 200 with the alert in its current state, so
    the client doesn't have to handle a separate "already read"
    code path.

    404 if the alert is not the caller's (same shape as the
    single-alert GET — we don't distinguish "doesn't exist" from
    "exists but isn't yours").

    Returns the updated `InboxItem` (concrete shape depends on
    `type`) so the client can splice it into the local list without
    a refetch.
    """
    if type == "weather":
        row = _mark_alert_read(current, alert_id, db)
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="alert not found",
            )
        return WeatherAlertPublic.model_validate(row)
    # type == "outfit_copy" (pattern-checked above)
    row = _mark_copy_alert_read(current, alert_id, db)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="alert not found",
        )
    return OutfitCopyAlertPublic.model_validate(row)


# ---------- PATCH /me/settings ----------

@router.patch("/settings", response_model=SettingsPublic)
def patch_settings(
    payload: SettingsUpdate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SettingsPublic:
    """Update the user's preferences. MVP only has `weather_alert_enabled`.

    The schema accepts `None` for any field so the client can PATCH
    a single field at a time. We never reset unspecified fields to
    None — they're left as-is.
    """
    if payload.weather_alert_enabled is not None:
        current.weather_alert_enabled = payload.weather_alert_enabled
    db.add(current)
    db.commit()
    db.refresh(current)
    return SettingsPublic.model_validate(current)
