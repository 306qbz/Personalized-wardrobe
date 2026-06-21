"""WearRecord routes: mark, list history, calendar aggregation.

ADR-0001 lives in this file's behaviour: POST /wear-records requires
`outfit_id` (a Pydantic `min_length=1` field makes 400-ish on missing
return 422 from the framework, but the user-facing error stays clear).
Cross-user outfit ids return 404 — we don't leak the existence of other
users' outfits.

The history endpoint embeds resolved outfit fields (name + item ids +
per-item deleted flag) so the UI can render a single row without a
second round-trip. When the underlying outfit is soft-deleted we
substitute placeholder strings rather than 404, because the wear
record itself is a valid historical fact (ADR-0001) and the user
should still see it in their timeline.

Issue 11.1 adds `GET /wear-records/calendar?month=YYYY-MM` — a
month-aggregated view that returns one entry per day in the requested
month (empty days included) so the frontend's month grid never has
to fill gaps itself.
"""
import calendar as cal_mod
import uuid
from datetime import date as date_cls, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ClothingItem, Outfit, User, WearRecord
from ..models.enums import Season
from ..schemas.wear_record import (
    CalendarDay,
    CalendarMonth,
    WearRecordCreate,
    WearRecordList,
    WearRecordOut,
)

router = APIRouter(prefix="/wear-records", tags=["wear-record"])


# ---------- helpers ----------

def _resolve_outfit_snapshot(
    db: Session, outfit: Outfit
) -> tuple[str, List[str], List[bool], str, List[str]]:
    """Returns (outfit_name, item_ids, item_deleted_flags, occasion, seasons).

    If `outfit` is soft-deleted, returns a placeholder name and empty
    item list (the wear record still belongs to the user; the UI shows
    "该搭配已删除" with no thumbnails).
    """
    if outfit is None or outfit.deleted_at is not None:
        return ("该搭配已删除", [], [], "", [])

    item_ids: List[str] = list(outfit.item_ids or [])

    if not item_ids:
        return (outfit.name, [], [], outfit.occasion or "", list(outfit.seasons or []))

    # Look up which of the outfit's items are soft-deleted (the row stays
    # so the reference resolves; the UI uses the flag to render a
    # placeholder thumbnail). One round-trip, no N+1.
    deleted_set = set(
        db.scalars(
            select(ClothingItem.id).where(
                ClothingItem.id.in_(item_ids),
                ClothingItem.deleted_at.is_not(None),
            )
        )
    )
    deleted_flags = [i in deleted_set for i in item_ids]
    return (
        outfit.name,
        item_ids,
        deleted_flags,
        outfit.occasion or "",
        list(outfit.seasons or []),
    )


def _to_out(
    record: WearRecord,
    snapshot: tuple[str, List[str], List[bool], str, List[str]],
) -> WearRecordOut:
    name, item_ids, deleted_flags, occasion, seasons = snapshot
    return WearRecordOut(
        id=record.id,
        outfit_id=record.outfit_id,
        date=record.date,
        created_at=record.created_at,
        outfit_name=name,
        outfit_item_ids=item_ids,
        outfit_item_deleted=deleted_flags,
        outfit_occasion=occasion,
        outfit_seasons=seasons,
    )


def _hydrate_records(
    db: Session, records: List[WearRecord]
) -> List[WearRecordOut]:
    """Resolve a batch of wear records into WearRecordOut with the
    embedded outfit snapshot. Two round-trips total regardless of
    record count (one for the outfits, one for the per-item deleted
    flags). Shared by `list_wear_records` and `get_calendar` so the
    batching logic lives in one place.

    Records whose outfit is gone (None) or soft-deleted render with
    the placeholder name + empty item list — the wear record itself
    is a valid historical fact (ADR-0001).
    """
    if not records:
        return []

    outfit_ids = {r.outfit_id for r in records}
    outfits_by_id: dict[str, Outfit] = {}
    if outfit_ids:
        for o in db.scalars(select(Outfit).where(Outfit.id.in_(outfit_ids))):
            outfits_by_id[o.id] = o

    per_record_item_ids: Dict[str, List[str]] = {}
    all_item_ids: set[str] = set()
    for r in records:
        outfit = outfits_by_id.get(r.outfit_id)
        if outfit is None or outfit.deleted_at is not None:
            per_record_item_ids[r.id] = []
            continue
        ids = list(outfit.item_ids or [])
        per_record_item_ids[r.id] = ids
        all_item_ids.update(ids)

    deleted_item_ids: set[str] = set()
    if all_item_ids:
        for cid in db.scalars(
            select(ClothingItem.id).where(
                ClothingItem.id.in_(all_item_ids),
                ClothingItem.deleted_at.is_not(None),
            )
        ):
            deleted_item_ids.add(cid)

    out: List[WearRecordOut] = []
    for r in records:
        outfit = outfits_by_id.get(r.outfit_id)
        if outfit is None or outfit.deleted_at is not None:
            name = "该搭配已删除"
            ids: List[str] = []
            flags: List[bool] = []
            seasons: List[str] = []
            occasion = ""
        else:
            name = outfit.name
            ids = per_record_item_ids[r.id]
            flags = [i in deleted_item_ids for i in ids]
            seasons = [Season(s) for s in (outfit.seasons or [])]
            occasion = outfit.occasion or ""
        out.append(
            WearRecordOut(
                id=r.id,
                outfit_id=r.outfit_id,
                date=r.date,
                created_at=r.created_at,
                outfit_name=name,
                outfit_item_ids=ids,
                outfit_item_deleted=flags,
                outfit_occasion=occasion,
                outfit_seasons=seasons,
            )
        )
    return out


def _parse_month(month: Optional[str]) -> str:
    """Validate `month` is `YYYY-MM` and return it; default to current
    month when `None`. 400 on bad format."""
    if month is None:
        today = date_cls.today()
        return f"{today.year:04d}-{today.month:02d}"
    try:
        parsed = datetime.strptime(month, "%Y-%m").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="`month` must be YYYY-MM")
    # Re-canonicalise to zero-padded form so "2026-6" → "2026-06".
    return f"{parsed.year:04d}-{parsed.month:02d}"


# ---------- mark ----------

@router.post(
    "",
    response_model=WearRecordOut,
    status_code=status.HTTP_201_CREATED,
    tags=["wear-record"],
)
def create_wear_record(
    payload: WearRecordCreate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WearRecordOut:
    """Mark that the user wore `outfit_id` on `date`.

    ADR-0001: `outfit_id` is required (Pydantic field is `min_length=1`
    on a non-Optional str, so a missing field returns 422 with a clear
    message). Cross-user outfit ids return 404 (don't leak existence).
    Duplicates on the same day for the same outfit are allowed — the
    user might re-mark after a correction and we don't want to lose
    the record. The history view shows all records, most recent first.
    """
    outfit = db.get(Outfit, payload.outfit_id)
    if outfit is None or outfit.user_id != current.id:
        # 404 (not 403) so we don't leak the existence of other users'
        # outfits, and so the soft-deleted case also reads as "not found
        # from the user's perspective". ADR-0001 still keeps the wear
        # record itself intact; this only protects the create path.
        raise HTTPException(status_code=404, detail="outfit not found")

    record = WearRecord(
        id=str(uuid.uuid4()),
        user_id=current.id,
        outfit_id=outfit.id,
        date=payload.date,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    # Embed the resolved outfit snapshot. For a freshly-marked outfit
    # the deleted-flags will all be False; for an outfit whose items
    # were soft-deleted between mark and read, the flags surface
    # correctly.
    snapshot = _resolve_outfit_snapshot(db, outfit)
    return _to_out(record, snapshot)


# ---------- list history ----------

@router.get("", response_model=WearRecordList, tags=["wear-record"])
def list_wear_records(
    from_: Optional[date_cls] = Query(
        default=None,
        alias="from",
        description="Inclusive lower bound on `date`. Default: 30 days ago.",
    ),
    to: Optional[date_cls] = Query(
        default=None,
        description="Inclusive upper bound on `date`. Default: today.",
    ),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WearRecordList:
    """Return wear records in `[from_, to]`, ordered by `date` desc then
    `created_at` desc.

    Defaults to the last 30 days. The 7-day "最近穿过" badge on the
    wardrobe view is also fed by this endpoint (with a tighter range).
    """
    today = date_cls.today()
    if to is None:
        to = today
    if from_ is None:
        from_ = today - timedelta(days=30)

    if from_ > to:
        raise HTTPException(status_code=400, detail="`from` must be <= `to`")

    stmt = (
        select(WearRecord)
        .where(
            and_(
                WearRecord.user_id == current.id,
                WearRecord.date >= from_,
                WearRecord.date <= to,
            )
        )
        .order_by(WearRecord.date.desc(), WearRecord.created_at.desc())
    )
    records = list(db.scalars(stmt))
    items = _hydrate_records(db, records)
    return WearRecordList(items=items, total=len(items))


# ---------- calendar (issue 11.1, user story 44) ----------

@router.get("/calendar", response_model=CalendarMonth, tags=["wear-record"])
def get_calendar(
    month: Optional[str] = Query(
        default=None,
        description="Target month as YYYY-MM. Default: current month.",
    ),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CalendarMonth:
    """Return the user's wear records for the requested month,
    grouped by date. The response always contains one entry per day
    in the month (including empty days), so the frontend's month
    grid never has to fill gaps itself.

    `month` is validated server-side; bad format → 400. The echoed
    `month` field in the response is always the canonical
    zero-padded form (`2026-6` → `2026-06`).
    """
    canonical = _parse_month(month)
    year_str, month_str = canonical.split("-")
    year = int(year_str)
    month_num = int(month_str)

    # `calendar.monthrange` returns (weekday_of_first, num_days).
    # weekday_of_first: Mon=0 … Sun=6. The cell grid is rendered by
    # the frontend using its own weekday convention; we only need
    # the day count here.
    _, num_days = cal_mod.monthrange(year, month_num)
    first = date_cls(year, month_num, 1)
    last = date_cls(year, month_num, num_days)

    rows = list(
        db.scalars(
            select(WearRecord)
            .where(
                and_(
                    WearRecord.user_id == current.id,
                    WearRecord.date >= first,
                    WearRecord.date <= last,
                )
            )
            .order_by(WearRecord.date.asc(), WearRecord.created_at.asc())
        )
    )

    # Hydrate once for all records, then group by date.
    hydrated = _hydrate_records(db, rows)
    by_date: Dict[date_cls, List[WearRecordOut]] = {first + timedelta(days=i): [] for i in range(num_days)}
    for rec in hydrated:
        by_date[rec.date].append(rec)

    days = [
        CalendarDay(date=d, records=by_date[d])
        for d in sorted(by_date.keys())
    ]
    return CalendarMonth(month=canonical, days=days)


# ---------- count helper (used by the outfit router) ----------

def count_wear_records(db: Session, user_id: str, outfit_id: str) -> int:
    """How many wear records reference this outfit for this user.

    Used by the outfit router's `_to_out` to populate `wear_count`. Kept
    in this module so the wear-record SQL stays in one place.
    """
    return int(
        db.scalar(
            select(func.count(WearRecord.id)).where(
                WearRecord.user_id == user_id,
                WearRecord.outfit_id == outfit_id,
            )
        )
        or 0
    )


def count_and_last_worn_for_outfits(
    db: Session, user_id: str, outfit_ids: List[str]
) -> Dict[str, Tuple[int, Optional[date_cls]]]:
    """One batched query → `(count, last_worn_at)` per outfit.

    Used by `GET /outfits` so the list endpoint stays at two SQL
    round-trips regardless of how many outfits the user has (one for
    the outfits themselves, one for this aggregation). Outfits with no
    wear records are absent from the result; callers should treat
    absence as `(0, None)`.

    Issue 11.3: previously `_to_out` ran `count_wear_records` per
    outfit (N+1); the batched version reads the same info in one
    `GROUP BY outfit_id` and also returns `MAX(date)` for the
    `last_worn_at` field.
    """
    if not outfit_ids:
        return {}
    rows = db.execute(
        select(
            WearRecord.outfit_id,
            func.count(WearRecord.id),
            func.max(WearRecord.date),
        )
        .where(
            WearRecord.user_id == user_id,
            WearRecord.outfit_id.in_(outfit_ids),
        )
        .group_by(WearRecord.outfit_id)
    ).all()
    out: Dict[str, Tuple[int, Optional[date_cls]]] = {}
    for oid, cnt, last in rows:
        out[oid] = (int(cnt or 0), last)
    return out


# ---------- last-worn helpers (used by outfit + clothing routers) ----------

def last_worn_for_outfit(db: Session, user_id: str, outfit_id: str) -> Optional[date_cls]:
    """The most-recent date the user wore `outfit_id`, or None.

    Used by the outfit router's `_to_out` to populate `last_worn_at`.
    Single outfit → single MAX(date) query. Soft-deleted outfits
    still report a `last_worn_at` if they were worn before deletion —
    the historical fact stands (ADR-0001).
    """
    return db.scalar(
        select(func.max(WearRecord.date)).where(
            WearRecord.user_id == user_id,
            WearRecord.outfit_id == outfit_id,
        )
    )


def last_worn_for_items(
    db: Session, user_id: str, item_ids: List[str]
) -> Dict[str, date_cls]:
    """Batch-resolve `last_worn_at` for many items.

    An item is "worn" when it appears in any outfit's `item_ids` list
    AND that outfit has a wear record. We resolve via the user's
    outfits (Python side, because `item_ids` is a JSON column —
    cross-dialect SQL JSON-array-element matching is fragile), then
    one `MAX(date) GROUP BY outfit_id` for all relevant outfits.

    Returns a dict keyed by item_id; items with no wear history are
    absent (callers should treat absence as None).

    Issue 11.3: this powers the wardrobe grid's "上次穿:N 天前" line
    on the clothing detail page, without an N+1.
    """
    if not item_ids:
        return {}

    # Pull the user's (live + soft-deleted) outfits. Soft-deleted
    # outfits count — if the user wore it on date X and then deleted
    # the outfit later, "last worn" is still X.
    user_outfits = list(
        db.scalars(select(Outfit).where(Outfit.user_id == user_id))
    )

    # Build the reverse map: item_id → set of outfit_ids that contain it.
    item_to_outfits: Dict[str, set[str]] = {iid: set() for iid in item_ids}
    for o in user_outfits:
        for iid in o.item_ids or []:
            if iid in item_to_outfits:
                item_to_outfits[iid].add(o.id)

    # Collect the outfit ids that matter (those containing any of the
    # requested items), then one grouped MAX(date) for all of them.
    relevant_outfit_ids: set[str] = set()
    for iid in item_ids:
        relevant_outfit_ids.update(item_to_outfits.get(iid, set()))

    if not relevant_outfit_ids:
        return {}

    outfit_max_dates = {
        oid: d
        for oid, d in db.execute(
            select(WearRecord.outfit_id, func.max(WearRecord.date))
            .where(
                WearRecord.user_id == user_id,
                WearRecord.outfit_id.in_(relevant_outfit_ids),
            )
            .group_by(WearRecord.outfit_id)
        ).all()
        if d is not None
    }

    # Roll up: each item's last_worn_at is the MAX of all its outfits'
    # last_worn_at values (None if no outfit has any wear records).
    out: Dict[str, date_cls] = {}
    for iid in item_ids:
        outfit_ids = item_to_outfits[iid]
        dates = [outfit_max_dates[oid] for oid in outfit_ids if oid in outfit_max_dates]
        if dates:
            out[iid] = max(dates)
    return out
