"""Plaza routes: public browse + copy (issue 13.1).

Endpoints
---------
GET  /plaza
    Paginated list of public outfits, ordered by `published_at DESC`.
    Optional filters: `occasion` (exact match) and `season` (any of the
    outfit's items must have this season). Default page size 20, max
    50. Every response is privacy-first: no `user_id`, `created_by`,
    or owner email. The plaza is open to **all auth users including
    the author** — owners see their own public outfits in the same
    shape as everyone else.

GET  /plaza/{outfit_id}
    Plaza detail by id. 404 when the outfit is private, soft-deleted,
    or doesn't exist. The response is the full PlazaItem list (no
    thumbnail cap) plus the same popularity + metadata fields as the
    summary. Author identity is intentionally absent.

POST /plaza/{outfit_id}/copy
    Copy every item in the source outfit into the caller's wardrobe
    as new `ClothingItem` rows with `source=COPIED` and image bytes
    physically copied (not referenced) to `uploads/<caller_id>/<uuid>.<ext>`.
    One `OutfitCopy` row records the event in the same transaction.

    Failure modes (in evaluation order):
      - 404 `"outfit not public"` — outfit not found / soft-deleted /
        not public. Same shape for every "not viewable" reason so we
        don't leak the difference.
      - 400 `"outfit contains soft-deleted item: [...]"` — refuse to
        copy a half-broken outfit; the caller should see this clearly
        rather than get a confusing 409 on a hash that doesn't exist
        in their wardrobe.
      - 429 `"daily copy limit exceeded"` — caller's copy count for
        today (UTC) has reached `MAX_COPIES_PER_DAY` (30). 429 not
        403: this is a transient rate cap, not a permission failure.
      - 409 `"image already in wardrobe: [...]"` — at least one
        source item's image hash already exists in the caller's
        wardrobe. The detail lists every conflicting source-item id
        so the caller knows which items to skip.

    Per-user image_hash dedupe is enforced BEFORE any file is
    written. The whole operation runs in one transaction; any
    failure rolls back all newly created items + the OutfitCopy row.

    Issue 14.1: after the copy commits successfully, a separate
    `OutfitCopyAlert` row is written to the source outfit's
    `recipient_user_id` so the owner sees "《xxx》被复制了 N 件" in
    their inbox. Self-copy (outfit owner copies their own outfit)
    is skipped. The alert write runs in its own transaction and a
    failure there does NOT 500 the copy — the copy is the primary
    deliverable, the alert is a notification surface.
"""
import logging
import uuid
from datetime import date as date_cls, datetime, time, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (
    ClothingItem,
    ClothingSource,
    ClothingStatus,
    Outfit,
    OutfitCopy,
    OutfitCopyAlert,
    Season,
    User,
)
from ..schemas.plaza import (
    CopyResult,
    PlazaItem,
    PlazaList,
    PlazaOutfitDetail,
    PlazaOutfitSummary,
)
from ..storage import StorageError, copy_image_bytes

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/plaza", tags=["plaza"])


# ---------- tunables ----------

# Plaza copy rate limit. Hardcoded at 30/UTC-day/user per spec. The
# current implementation is intentionally simple (UTC-day boundary +
# one COUNT(*) query) because (a) OutfitCopy rows are cheap to count
# and (b) the limit only matters at abuse scale, where the user can
# retry tomorrow. A future "env-var + sliding window" change is
# tracked in the issue 13.3 handoff as a known limitation.
MAX_COPIES_PER_DAY: int = 30

# Plaza list pagination bounds. Default 20 keeps the first page
# lightweight (4 thumbnails × 20 = 80 images); max 50 caps the
# worst case for "load all" debugging.
DEFAULT_PAGE_SIZE: int = 20
MAX_PAGE_SIZE: int = 50

# Plaza list thumbnail cap. Issue 13.2's PlazaOutfitCard renders
# thumbnails in a 2×2 grid; capping at 4 keeps the card shape stable
# regardless of source outfit size.
THUMBNAIL_CAP: int = 4

# Plaza "popular" sort window (issue 15.1). 7 UTC days balances
# freshness ("trending now") against stability (a single viral day
# doesn't dominate forever). Outfits with 0 copies in the window
# still appear in the result — sorted to the bottom by
# `published_at DESC` — so newly-published outfits aren't invisible.
# The constant is a plain module-level int for MVP; a future env-var
# override is a one-line refactor.
POPULAR_WINDOW_DAYS: int = 7

# Plaza list sort modes (issue 15.1). Pattern-validated on the
# FastAPI Query() so an unknown value is a 422 from the framework
# rather than a silent fall-through.
PLAZA_SORT_RECENT: str = "recent"
PLAZA_SORT_POPULAR: str = "popular"
PLAZA_SORT_PATTERN: str = f"^({PLAZA_SORT_RECENT}|{PLAZA_SORT_POPULAR})$"


# ---------- helpers ----------

def _to_plaza_item(item: ClothingItem) -> PlazaItem:
    """Project a `ClothingItem` row to the privacy-first `PlazaItem`.

    Field set is a strict subset of `ClothingItemOut`. The missing
    fields are status / source / last_worn_at / cv_raw_response /
    created_at / updated_at / deleted_at / tags — none of which the
    plaza browse should reveal. Author identity is intentionally
    absent (see module docstring).
    """
    return PlazaItem(
        id=item.id,
        name=item.name,
        category=item.category,
        color_primary=item.color_primary,
        color_secondary=item.color_secondary,
        image_url=item.image_url,
    )


def _count_copies(db: Session, source_outfit_id: str) -> int:
    """`SELECT COUNT(*) FROM outfit_copies WHERE source_outfit_id = :id`.

    Used by both list and detail endpoints to populate the public
    `copy_count` field. This is N+1 in the list endpoint (one query
    per visible outfit). Plaza list is capped at 50 rows so the
    worst case is 50 small aggregates; documented as a known
    limitation in the issue 13.3 handoff. A future
    `GROUP BY source_outfit_id` batched query is the obvious
    optimisation when this becomes a hot path.
    """
    return int(
        db.scalar(
            select(func.count(OutfitCopy.id)).where(
                OutfitCopy.source_outfit_id == source_outfit_id
            )
        )
        or 0
    )


def _resolve_items(db: Session, item_ids: List[str]) -> Dict[str, ClothingItem]:
    """Batched fetch of `ClothingItem` rows by id. Items that are
    soft-deleted or no longer exist are simply absent from the
    returned map; callers decide what to do with that.
    """
    if not item_ids:
        return {}
    return {
        c.id: c
        for c in db.scalars(select(ClothingItem).where(ClothingItem.id.in_(item_ids)))
    }


def _resolve_live_items(db: Session, item_ids: List[str]) -> Dict[str, ClothingItem]:
    """Like `_resolve_items` but excludes soft-deleted rows. Used by
    the copy endpoint's "outfit contains soft-deleted item" guard so
    we can refuse to copy a half-broken outfit even when the
    soft-deleted row still exists in the table.
    """
    if not item_ids:
        return {}
    return {
        c.id: c
        for c in db.scalars(
            select(ClothingItem).where(
                ClothingItem.id.in_(item_ids),
                ClothingItem.deleted_at.is_(None),
            )
        )
    }


# ---------- GET /plaza ----------

@router.get("", response_model=PlazaList, tags=["plaza"])
def list_plaza(
    occasion: Optional[str] = Query(
        default=None,
        description="Exact match against `Outfit.occasion` (free-text).",
    ),
    season: Optional[Season] = Query(
        default=None,
        description="If set, only outfits whose items include this season are returned.",
    ),
    sort: str = Query(
        default=PLAZA_SORT_RECENT,
        pattern=PLAZA_SORT_PATTERN,
        description=(
            "recent=published_at DESC (default). "
            "popular=copy count in the last 7 UTC days DESC, "
            "tiebreak by published_at DESC."
        ),
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlazaList:
    """List public outfits, newest-published first.

    Thin FastAPI wrapper around `_list_plaza_query`. The split exists
    so the unit-test suite can call the implementation with plain
    Python types — when `Query(default=None)` is the function default
    in this signature, calling `list_plaza()` directly (without going
    through FastAPI's dependency injection) leaves the default as a
    `Query` instance rather than `None`, which would corrupt the SQL
    bind values. The wrapper here resolves everything to plain types
    before delegating.

    Issue 15.1: the `sort` query param selects between
    `recent` (default; behaviour unchanged from 13.1) and `popular`
    (7-day copy-count DESC with `published_at DESC` tiebreak).
    """
    return _list_plaza_query(
        db=db,
        viewer=current,
        occasion=occasion,
        season=season,
        sort=sort,
        page=page,
        page_size=page_size,
    )


def _list_plaza_query(
    db: Session,
    viewer: User,
    occasion: Optional[str],
    season: Optional[Season],
    sort: str,
    page: int,
    page_size: int,
) -> PlazaList:
    """Pure implementation of the plaza list endpoint. Takes plain
    Python types (no FastAPI Query() / Depends()); safe to call from
    the unit-test suite.

    Filters:
      - `occasion`: exact match on `Outfit.occasion` (SQL filter,
        applied to both the page query and the total count).
      - `season`: at least one item in the outfit must have this
        season. Applied in Python *after* the page fetch because
        `item_ids` is a JSON column with dialect-specific semantics;
        the worst case is the page shrinks below `page_size` when
        filtering is active. `total` reflects the pre-season-filter
        count (the season filter is a UI suggestion, not a paginated
        exact match).

    Sort (issue 15.1):
      - `recent` (default): `ORDER BY published_at DESC`. Byte-level
        identical to the 13.1 behaviour.
      - `popular`: `ORDER BY COALESCE(windowed_copy_count, 0) DESC,
        published_at DESC`. `windowed_copy_count` is a per-outfit
        `COUNT(*)` over `outfit_copies` rows with
        `copied_at >= now - POPULAR_WINDOW_DAYS`. The composite
        index `ix_outfit_copies_source_time(source_outfit_id,
        copied_at)` covers the scan; the subquery runs once per
        request and joins to the page query via `OUTER JOIN` so
        outfits with no copies in the window are kept (COALESCE → 0,
        sorted to the bottom by published_at DESC within the
        zero-count group).

    Pagination uses `(page - 1) * page_size` as offset. Offsets
    beyond the total return an empty `items` list with the correct
    `total` so the client can recover from a stale page index.

    `total` is sort-independent: it counts the rows that survive
    `WHERE`, not the order. The popular sort can therefore report a
    page whose first row has `copy_count == 0` — that's expected
    (newly-published, not-yet-copied outfits rank last).
    """
    # `viewer` is currently unused at the SQL layer (plaza browse is
    # open to all auth users including the author), but the parameter
    # is part of the public signature so the router wrapper can pass
    # the auth-resolved user and a future per-user filter (e.g.
    # "hide outfits I've already copied") can be added without
    # rewriting the call sites.
    del viewer  # silence unused-arg lint

    # ---- WHERE clause (shared by count + page query for the SQL filters) ----
    where_clauses = [Outfit.is_public.is_(True), Outfit.deleted_at.is_(None)]
    if occasion:
        where_clauses.append(Outfit.occasion == occasion)

    total = int(
        db.scalar(select(func.count(Outfit.id)).where(*where_clauses)) or 0
    )

    if sort == PLAZA_SORT_POPULAR:
        # Per-outfit copy count in the last `POPULAR_WINDOW_DAYS`
        # UTC days. The subquery is built once per request and the
        # window is computed at request time (no caching across
        # requests — the count is cheap and a stale window would
        # show "trending" outliers that already cooled off).
        since = datetime.now(timezone.utc) - timedelta(
            days=POPULAR_WINDOW_DAYS
        )
        windowed_counts = (
            select(
                OutfitCopy.source_outfit_id.label("src"),
                func.count().label("cnt"),
            )
            .where(OutfitCopy.copied_at >= since)
            .group_by(OutfitCopy.source_outfit_id)
            .subquery()
        )
        # COALESCE folds NULL (no copies in window) → 0 so the sort
        # is dialect-stable: SQLite and PostgreSQL disagree on
        # `NULLS FIRST` vs `NULLS LAST` for plain `ORDER BY x DESC`,
        # but they agree on `COALESCE(x, 0) DESC`.
        page_stmt = (
            select(Outfit)
            .where(*where_clauses)
            .outerjoin(
                windowed_counts, windowed_counts.c.src == Outfit.id
            )
            .order_by(
                func.coalesce(windowed_counts.c.cnt, 0).desc(),
                Outfit.published_at.desc(),
            )
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    else:
        # `recent` (default) — byte-identical to the 13.1 query.
        page_stmt = (
            select(Outfit)
            .where(*where_clauses)
            .order_by(Outfit.published_at.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    candidates = list(db.scalars(page_stmt))

    # ---- season filter (Python-side, post-fetch) ----
    if season is not None:
        target = season.value
        kept: List[Outfit] = []
        for o in candidates:
            ids = list(o.item_ids or [])
            if not ids:
                continue
            items_by_id = _resolve_items(db, ids)
            if any(
                target in (items_by_id[i].seasons or [])
                for i in ids
                if i in items_by_id
            ):
                kept.append(o)
        candidates = kept

    # ---- assemble summaries ----
    # Batched item fetch across all surviving candidates (one query,
    # not N+1). Then per-candidate: count, thumbnails (≤ 4), copy-count
    # (this one *is* N+1; see `_count_copies` docstring).
    all_item_ids: set[str] = set()
    for o in candidates:
        all_item_ids.update(list(o.item_ids or []))
    items_by_id = _resolve_items(db, list(all_item_ids))

    summaries: List[PlazaOutfitSummary] = []
    for o in candidates:
        ids = list(o.item_ids or [])
        item_count = len(ids)
        # First up-to-THUMBNAIL_CAP live items become thumbnails.
        # If fewer than THUMBNAIL_CAP live, `thumbnails` is the full
        # live list and `has_more_items` is False.
        live_ids = [i for i in ids if i in items_by_id]
        thumb_ids = live_ids[:THUMBNAIL_CAP]
        thumbnails = [_to_plaza_item(items_by_id[i]) for i in thumb_ids]
        summaries.append(
            PlazaOutfitSummary(
                id=o.id,
                name=o.name,
                occasion=o.occasion,
                seasons=[Season(s) for s in (o.seasons or [])],
                item_count=item_count,
                thumbnails=thumbnails,
                has_more_items=item_count > len(thumbnails),
                published_at=o.published_at,
                copy_count=_count_copies(db, o.id),
            )
        )

    return PlazaList(items=summaries, page=page, page_size=page_size, total=total)


# ---------- GET /plaza/{outfit_id} ----------

@router.get("/{outfit_id}", response_model=PlazaOutfitDetail, tags=["plaza"])
def get_plaza_outfit(
    outfit_id: str,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PlazaOutfitDetail:
    """Plaza detail by id.

    404 when:
      - the outfit doesn't exist
      - the outfit is soft-deleted
      - the outfit is private (the owner can see their own outfit via
        `/outfits/{id}`, but it's not on the plaza browse)

    All three "not viewable" cases share the same detail string
    (`"outfit not public"`) so a client can't tell whether the row
    exists at all — same privacy stance as the cross-user 404 on the
    owner-only outfit endpoints.

    Response field set is privacy-first: no `user_id`, `created_by`,
    or owner email. Owners of their own public outfits see the same
    shape as every other viewer — there's no field that distinguishes
    "viewer" from "author".
    """
    outfit = db.get(Outfit, outfit_id)
    if (
        outfit is None
        or outfit.deleted_at is not None
        or not outfit.is_public
    ):
        raise HTTPException(status_code=404, detail="outfit not public")

    ids = list(outfit.item_ids or [])
    items_by_id = _resolve_items(db, ids)
    # Plaza detail returns the full items list, silently skipping any
    # id that no longer resolves (soft-deleted between publish and
    # read). The publish-time guard should have caught this; refusing
    # the read would lock the browse view into a 404 the author can't
    # fix without re-publishing.
    plaza_items = [_to_plaza_item(items_by_id[i]) for i in ids if i in items_by_id]

    return PlazaOutfitDetail(
        id=outfit.id,
        name=outfit.name,
        occasion=outfit.occasion,
        seasons=[Season(s) for s in (outfit.seasons or [])],
        items=plaza_items,
        published_at=outfit.published_at,
        copy_count=_count_copies(db, outfit.id),
    )


# ---------- POST /plaza/{outfit_id}/copy ----------

def _copies_today(db: Session, copier_user_id: str) -> int:
    """How many copies `copier_user_id` has made since UTC midnight.

    Plaza copy rate limit is per-UTC-day per user (issue 13.1). UTC
    is the natural choice because the column is stored with tzinfo
    and `today`'s calendar date in UTC is stable across timezones.
    Anchoring on local-midnight would let users near the date line
    effectively get a 48-hour window when their local "today" spans
    two UTC days — that's not what we want.
    """
    today_start = datetime.combine(date_cls.today(), time.min, tzinfo=timezone.utc)
    return int(
        db.scalar(
            select(func.count(OutfitCopy.id)).where(
                OutfitCopy.copier_user_id == copier_user_id,
                OutfitCopy.copied_at >= today_start,
            )
        )
        or 0
    )


@router.post(
    "/{outfit_id}/copy",
    response_model=CopyResult,
    status_code=status.HTTP_201_CREATED,
    tags=["plaza"],
)
def copy_plaza_outfit(
    outfit_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CopyResult:
    """Copy the outfit into the caller's wardrobe.

    Every item becomes a new `ClothingItem` row in the caller's
    wardrobe with `source=COPIED` and image bytes physically copied
    (not referenced) to `uploads/<caller_id>/<uuid>.<ext>`. One
    `OutfitCopy` row records the event for the owner's copy-count
    chip + any future analytics.

    The whole operation runs in one transaction. Any failure rolls
    back all newly created items + the OutfitCopy row, so a partial
    copy (e.g. one item copied, then a 409 on the second) never
    leaves the caller with half a wardrobe update.

    See module docstring for the failure-mode table.
    """
    # 1. Load + 404 fast-path. All three "not viewable" reasons share
    #    the same detail string so we don't leak existence.
    outfit = db.get(Outfit, outfit_id)
    if outfit is None or outfit.deleted_at is not None or not outfit.is_public:
        raise HTTPException(status_code=404, detail="outfit not public")

    # 2. All source items must still be live. The publish endpoint
    #    enforced this at publish time, but a source author could
    #    soft-delete an item post-publish without un-publishing.
    #    We refuse rather than 409'ing the caller's image_hash check
    #    with a confusing detail — "your copy can't include this
    #    soft-deleted item" is the clearest signal. Note we use the
    #    soft-delete-aware `_resolve_live_items` here, not
    #    `_resolve_items` — the row can still exist in the table
    #    with `deleted_at` set, and we want to treat that as
    #    "missing" for this gate.
    src_ids = list(outfit.item_ids or [])
    src_items_by_id = _resolve_live_items(db, src_ids)
    dead = [i for i in src_ids if i not in src_items_by_id]
    if dead:
        raise HTTPException(
            status_code=400,
            detail=f"outfit contains soft-deleted item: {dead}",
        )

    # 3. Rate limit. Checked BEFORE the per-item work so an over-limit
    #    caller doesn't pay the dedupe-query cost.
    if _copies_today(db, current.id) >= MAX_COPIES_PER_DAY:
        raise HTTPException(
            status_code=429, detail="daily copy limit exceeded"
        )

    # 4. Per-user image_hash dedupe. Single batched SELECT — collect
    #    ALL conflicts before raising 409 so the caller sees the full
    #    list and can resolve duplicates in one pass.
    src_items = [src_items_by_id[i] for i in src_ids]
    src_hashes = [s.image_hash for s in src_items]
    if src_hashes:
        existing_rows = db.execute(
            select(ClothingItem.id, ClothingItem.image_hash).where(
                ClothingItem.user_id == current.id,
                ClothingItem.image_hash.in_(src_hashes),
                ClothingItem.deleted_at.is_(None),
            )
        ).all()
        existing_hashes = {h: iid for iid, h in existing_rows}
        conflicts = [s.id for s in src_items if s.image_hash in existing_hashes]
        if conflicts:
            raise HTTPException(
                status_code=409,
                detail=f"image already in wardrobe: {conflicts}",
            )

    # 5. Byte-copy each image + build the new ClothingItem rows.
    new_item_ids: List[str] = []
    new_items: List[ClothingItem] = []
    try:
        for s in src_items:
            new_url, new_hash, _size = copy_image_bytes(current.id, s.image_url)
            new_id = str(uuid.uuid4())
            new_item_ids.append(new_id)
            # `copy_image_bytes` returns the same hash as the source
            # (it's a byte-level copy), so re-checking against
            # `src.image_hash` is redundant — but using `new_hash`
            # makes the data flow obvious and survives any future
            # change in the storage helper.
            new_items.append(
                ClothingItem(
                    id=new_id,
                    user_id=current.id,
                    name=s.name,
                    category=s.category,
                    color_primary=s.color_primary,
                    color_secondary=s.color_secondary,
                    seasons=list(s.seasons or []),
                    tags=list(s.tags or []),
                    thickness=s.thickness,
                    image_url=new_url,
                    image_hash=new_hash,
                    status=ClothingStatus.CONFIRMED.value,
                    source=ClothingSource.COPIED.value,
                    # cv_raw_response intentionally NOT carried over.
                    # The CV provider's view of the source image is
                    # irrelevant to the caller's copy — the user
                    # confirmed the copy action explicitly, and the
                    # category/color/seasons here were already
                    # human-confirmed at the source outfit's
                    # creation time.
                )
            )
    except StorageError as e:
        # Source image was unreadable / missing / over the size cap.
        # Translate to a 400 so the client gets a clear signal. The
        # source author can't recover a missing file, but the client
        # should know the copy failed for a specific reason rather
        # than retrying blindly.
        raise HTTPException(status_code=400, detail=f"copy image failed: {e}")

    # 6 + 7. Persist in one transaction. `db.commit()` covers both the
    # new ClothingItems and the OutfitCopy row, so a failure on the
    # OutfitCopy insert rolls back the items too.
    for item in new_items:
        db.add(item)
    db.add(
        OutfitCopy(
            id=str(uuid.uuid4()),
            source_outfit_id=outfit.id,
            copier_user_id=current.id,
        )
    )
    db.commit()

    # 8. Issue 14.1: notify the source outfit's owner that their
    #    outfit was just copied. The decision (skip on self-copy,
    #    best-effort write otherwise) lives in
    #    `_write_copy_alert_if_needed` so the unit tests can exercise
    #    the skip-on-self-copy branch without going through the
    #    HTTP path (real self-copy would 409 on the per-user
    #    image_hash dedupe before reaching this step).
    _write_copy_alert_if_needed(outfit, current, db, len(new_item_ids))

    return CopyResult(source_outfit_id=outfit.id, new_item_ids=new_item_ids)


def _write_copy_alert_if_needed(
    outfit: Outfit, copier: User, db: Session, item_count: int
) -> None:
    """Write an `OutfitCopyAlert` for the source outfit's owner when
    a copy succeeds (issue 14.1). Skipped on self-copy (the copier
    IS the owner — no signal to write). Best-effort: a transient DB
    error here does NOT raise; the copy itself is the primary
    deliverable, the alert is a notification surface.

    Runs in its own transaction so a failure doesn't poison the
    already-committed copy.

    Extracted from `copy_plaza_outfit` so the unit tests can call it
    directly with the self-copy case (which the HTTP endpoint can't
    actually reach — the per-user image_hash dedupe 409s self-copy
    before the alert write).
    """
    if outfit.user_id == copier.id:
        # Self-copy: no signal to write.
        return
    try:
        db.add(
            OutfitCopyAlert(
                id=str(uuid.uuid4()),
                recipient_user_id=outfit.user_id,
                source_outfit_id=outfit.id,
                copier_user_id=copier.id,
                source_outfit_name=outfit.name,
                item_count=item_count,
            )
        )
        db.commit()
    except Exception:  # noqa: BLE001
        # Best-effort: the copy already succeeded. Rollback the
        # half-built alert so the next /me/inbox call doesn't see
        # a half-flushed row, then log for ops to follow up.
        db.rollback()
        logger.exception(
            "outfit copy alert write failed (copy still succeeded) "
            "source_outfit=%s copier=%s",
            outfit.id,
            copier.id,
        )
