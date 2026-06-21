"""Outfit routes: create, list, read, update, soft-delete, 我的场合 derive,
publish / unpublish / copy-count (issue 12.1).

The `item_ids` references are validated against the current user's
(non-deleted) ClothingItems at create/update time. A bad id list
returns 400 with the offending ids echoed back, so the UI can surface
them inline (e.g. "item X was deleted; remove it from this outfit").

`is_public` / `published_at` (issue 12.1) drive the plaza feed order
(issue 13). The toggle is idempotent on read but explicit on write:
double-publish returns 400 `already published` rather than silently
overwriting `published_at` — clients must unpublish-then-publish to
reset the feed position, which matches the "unpublish clears timestamp"
contract.

`wear_count` is populated from `count_wear_records` (issue 06). The
delete-flow prompt uses it to warn the user that historical references
will be retained as id-only.
"""
import uuid
from datetime import date as date_cls, datetime, timezone
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ClothingItem, Outfit, OutfitCopy, Season, User
from ..models.enums import FIXED_OCCASIONS
from ..schemas.outfit import (
    CopyCount,
    FromWearRecordCreate,
    Message,
    MyOccasions,
    OutfitCreate,
    OutfitList,
    OutfitOut,
    OutfitUpdate,
)
from .wear_record import (
    count_and_last_worn_for_outfits,
    count_wear_records,
    last_worn_for_outfit,
)

router = APIRouter(prefix="/outfits", tags=["outfit"])


# ---------- helpers ----------

def _to_out(
    db: Session,
    outfit: Outfit,
    wear_count: int | None = None,
    last_worn_at: Optional[date_cls] = None,
    *,
    wear_stats: Optional[Tuple[int, Optional[date_cls]]] = None,
) -> OutfitOut:
    """Map an Outfit row to its API DTO.

    `wear_stats` (issue 11.3) is the preferred way to populate
    `wear_count` + `last_worn_at`: pass `(count, last_worn_at)` from
    `count_and_last_worn_for_outfits` so the list endpoint avoids the
    N+1. Single-outfit endpoints can leave it None and the helper
    falls back to two focused queries (cheap because the row count is
    1).
    """
    if wear_stats is None:
        if wear_count is None:
            wear_count = count_wear_records(db, outfit.user_id, outfit.id)
        last_worn_at = last_worn_for_outfit(db, outfit.user_id, outfit.id)
    else:
        wear_count, last_worn_at = wear_stats
    return OutfitOut(
        id=outfit.id,
        name=outfit.name,
        item_ids=list(outfit.item_ids or []),
        occasion=outfit.occasion,
        seasons=[Season(s) for s in (outfit.seasons or [])],
        is_public=outfit.is_public,
        wear_count=wear_count,
        last_worn_at=last_worn_at,
        published_at=outfit.published_at,
        created_at=outfit.created_at,
        updated_at=outfit.updated_at,
        deleted_at=outfit.deleted_at,
    )


def _validate_item_ids(db: Session, user_id: str, item_ids: List[str]) -> List[str]:
    """Returns the list of bad ids (not found, not user's, or soft-deleted).
    Empty list means all ids are good. Caller is responsible for raising 400
    with this list echoed back.
    """
    if not item_ids:
        return []
    found = set(
        db.scalars(
            select(ClothingItem.id).where(
                ClothingItem.id.in_(item_ids),
                ClothingItem.user_id == user_id,
                ClothingItem.deleted_at.is_(None),
            )
        )
    )
    return [i for i in item_ids if i not in found]


def _season_values(seasons) -> List[str]:
    return [s.value if hasattr(s, "value") else str(s) for s in (seasons or [])]


def _load_owned_outfit_or_404(db: Session, outfit_id: str, user_id: str) -> Outfit:
    """Look up an outfit, enforce ownership + not-soft-deleted, 404 otherwise.

    Centralises the "404 (not 403) — don't leak existence" rule used
    across the read / update / delete / publish / unpublish / copy-count
    endpoints (issue 05 + 12.1). Cross-user access reads as 404, same
    shape as a row that doesn't exist.
    """
    outfit = db.get(Outfit, outfit_id)
    if outfit is None or outfit.deleted_at is not None or outfit.user_id != user_id:
        raise HTTPException(status_code=404, detail="not found")
    return outfit


def _soft_deleted_item_ids(db: Session, user_id: str, item_ids: List[str]) -> List[str]:
    """Return the subset of `item_ids` that are soft-deleted or not owned by user.

    Empty list means every id is good. Used by `publish` (issue 12.1)
    to refuse to put a broken outfit on the plaza — the browse view
    (issue 13) would otherwise render "该衣物已删除" placeholders to
    every other user.
    """
    if not item_ids:
        return []
    found = set(
        db.scalars(
            select(ClothingItem.id).where(
                ClothingItem.id.in_(item_ids),
                ClothingItem.user_id == user_id,
                ClothingItem.deleted_at.is_(None),
            )
        )
    )
    return [i for i in item_ids if i not in found]


# ---------- 我的场合 (derive from existing Outfits) ----------

@router.get("/occasions", response_model=MyOccasions, tags=["outfit"])
def list_my_occasions(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MyOccasions:
    """Fixed = the system 5; custom = distinct user values not in fixed,
    sorted by frequency desc then alpha. Empty custom list is fine.
    """
    rows = db.execute(
        select(Outfit.occasion)
        .where(Outfit.user_id == current.id, Outfit.deleted_at.is_(None))
    ).all()
    counts: dict[str, int] = {}
    fixed = set(FIXED_OCCASIONS)
    for (occ,) in rows:
        if not occ or occ in fixed:
            continue
        counts[occ] = counts.get(occ, 0) + 1
    custom = sorted(counts.keys(), key=lambda k: (-counts[k], k))
    return MyOccasions(fixed=list(FIXED_OCCASIONS), custom=custom)


# ---------- create ----------

@router.post(
    "",
    response_model=OutfitOut,
    status_code=status.HTTP_201_CREATED,
    tags=["outfit"],
)
def create_outfit(
    payload: OutfitCreate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitOut:
    bad = _validate_item_ids(db, current.id, payload.item_ids)
    if bad:
        raise HTTPException(
            status_code=400,
            detail=f"unknown or non-owned item_ids: {bad}",
        )

    outfit = Outfit(
        id=str(uuid.uuid4()),
        user_id=current.id,
        name=payload.name,
        item_ids=payload.item_ids,
        occasion=payload.occasion,
        seasons=_season_values(payload.seasons),
        is_public=False,
    )
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    # Brand-new outfit → no wear records. Pass the answer explicitly so
    # `_to_out` doesn't run two extra queries for a known-zero answer.
    return _to_out(db, outfit, wear_stats=(0, None))


# ---------- list ----------

@router.get("", response_model=OutfitList, tags=["outfit"])
def list_outfits(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitList:
    stmt = (
        select(Outfit)
        .where(Outfit.user_id == current.id, Outfit.deleted_at.is_(None))
        .order_by(Outfit.created_at.desc())
    )
    rows = list(db.scalars(stmt))
    # Issue 11.3: batch wear_count + last_worn_at across all outfits in
    # one query (was N+1 per-outfit counts; the batched version also
    # returns MAX(date) for free).
    stats = count_and_last_worn_for_outfits(
        db, current.id, [o.id for o in rows]
    )
    return OutfitList(
        items=[_to_out(db, o, wear_stats=stats.get(o.id)) for o in rows],
        total=len(rows),
    )


# ---------- read one ----------

@router.get("/{outfit_id}", response_model=OutfitOut, tags=["outfit"])
def get_outfit(
    outfit_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitOut:
    outfit = db.get(Outfit, outfit_id)
    if outfit is None or outfit.deleted_at is not None or outfit.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")
    return _to_out(db, outfit)


# ---------- update ----------

@router.patch("/{outfit_id}", response_model=OutfitOut, tags=["outfit"])
def update_outfit(
    outfit_id: str,
    payload: OutfitUpdate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitOut:
    outfit = db.get(Outfit, outfit_id)
    if outfit is None or outfit.deleted_at is not None or outfit.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")

    data = payload.model_dump(exclude_unset=True)

    if "item_ids" in data and data["item_ids"] is not None:
        bad = _validate_item_ids(db, current.id, data["item_ids"])
        if bad:
            raise HTTPException(
                status_code=400,
                detail=f"unknown or non-owned item_ids: {bad}",
            )

    if "seasons" in data and data["seasons"] is not None:
        data["seasons"] = _season_values(data["seasons"])

    for key, value in data.items():
        setattr(outfit, key, value)
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    return _to_out(db, outfit)


# ---------- soft delete ----------

@router.delete("/{outfit_id}", response_model=Message, tags=["outfit"])
def delete_outfit(
    outfit_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Message:
    from datetime import datetime, timezone

    outfit = db.get(Outfit, outfit_id)
    if outfit is None or outfit.deleted_at is not None or outfit.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")
    outfit.deleted_at = datetime.now(timezone.utc)
    db.add(outfit)
    db.commit()
    return Message(message="deleted")


# ---------- from wear-record (issue 11.1, user story 43) ----------

@router.post(
    "/from-wear-record/{wear_record_id}",
    response_model=OutfitOut,
    status_code=status.HTTP_201_CREATED,
    tags=["outfit"],
)
def create_from_wear_record(
    wear_record_id: str,
    payload: FromWearRecordCreate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitOut:
    """Create a new Outfit by copying the items from a historical wear
    record (issue 11.1, user story 43). The user picks a new name /
    occasion / seasons; the items come from the referenced record's
    outfit. A new wear record is NOT created — the new outfit is a
    fresh, independent entry that the user can later mark again.

    Failure modes:
      - wear record not found / cross-user → 404
      - underlying outfit is soft-deleted → 404 (no broken reference
        surfaces to the user)
      - any item the source outfit references is now soft-deleted →
        400 with the bad ids listed, so the user knows which item is
        gone before re-running
      - body validation → 422 (Pydantic)
    """
    from ..models import WearRecord  # local import to avoid a circular at module load

    record = db.get(WearRecord, wear_record_id)
    if record is None or record.user_id != current.id:
        # 404 (not 403) — same shape as the rest of the outfit router:
        # we don't leak the existence of other users' rows.
        raise HTTPException(status_code=404, detail="wear record not found")

    source_outfit = db.get(Outfit, record.outfit_id)
    if source_outfit is None or source_outfit.deleted_at is not None:
        # ADR-0001 keeps the wear record intact even when the source
        # outfit is gone, but for "create from this" we need the items
        # list to copy from. 404 mirrors the other not-found paths.
        raise HTTPException(status_code=404, detail="source outfit not found")

    item_ids = list(source_outfit.item_ids or [])
    bad = _validate_item_ids(db, current.id, item_ids)
    if bad:
        # Items that were alive when the wear record was marked but
        # have since been soft-deleted. Surface them so the user
        # can decide whether to recreate them or pick a different
        # historical record.
        raise HTTPException(
            status_code=400,
            detail=f"unknown or non-owned item_ids: {bad}",
        )

    outfit = Outfit(
        id=str(uuid.uuid4()),
        user_id=current.id,
        name=payload.name,
        item_ids=item_ids,
        occasion=payload.occasion,
        seasons=_season_values(payload.seasons),
        is_public=False,
    )
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    # Brand-new outfit → no wear records yet (issue 11.3).
    return _to_out(db, outfit, wear_stats=(0, None))


# ---------- visibility toggle (issue 12.1, user story 51) ----------
#
# The publish/unpublish endpoints are POSTs (not PATCH on is_public)
# because the action is a state transition, not a partial update:
# the only payload is the implied "publish now" — clients don't send
# a body. This also keeps the CSRF / non-GET rule obvious.

@router.post("/{outfit_id}/publish", response_model=OutfitOut, tags=["outfit"])
def publish_outfit(
    outfit_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitOut:
    """Make an outfit visible on the plaza (issue 12.1, ADR-0002).

    Failure modes:
      - 404 — not owner / not found / soft-deleted (same shape as the
        rest of the outfit router; we don't leak the existence of other
        users' rows)
      - 400 `"already published"` — caller already published this
        outfit; `published_at` is preserved so the plaza feed order
        stays stable (the user must `unpublish` first to reset the
        position)
      - 400 `"outfit contains soft-deleted item: [...]"` — refusing to
        put a broken outfit on the plaza; the browse view (issue 13)
        would otherwise show "该衣物已删除" placeholders to every other
        user

    On success: `is_public=True`, `published_at = now()` only if it was
    `None` before (idempotent on the timestamp).
    """
    outfit = _load_owned_outfit_or_404(db, outfit_id, current.id)

    if outfit.is_public:
        # Explicit 400 (not silent) so the client knows the current
        # state. published_at stays as-is — no feed reordering.
        raise HTTPException(status_code=400, detail="already published")

    bad = _soft_deleted_item_ids(db, current.id, list(outfit.item_ids or []))
    if bad:
        raise HTTPException(
            status_code=400,
            detail=f"outfit contains soft-deleted item: {bad}",
        )

    # Only stamp on the False→True transition. Subsequent publishes
    # after a publish→unpublish→publish cycle will get a fresh value.
    if outfit.published_at is None:
        outfit.published_at = datetime.now(timezone.utc)
    outfit.is_public = True
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    return _to_out(db, outfit)


@router.post("/{outfit_id}/unpublish", response_model=OutfitOut, tags=["outfit"])
def unpublish_outfit(
    outfit_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OutfitOut:
    """Take an outfit off the plaza (issue 12.1, ADR-0002).

    Failure modes:
      - 404 — same as publish
      - 400 `"not published"` — already private (no-op refused so the
        client gets a clear signal about current state)

    On success: `is_public=False`, `published_at=None`. Existing
    `OutfitCopy` rows are kept (ADR-0001 — historical fact). The owner
    can still see the copy-count for their own feedback; the outfit
    just no longer appears in the plaza browse.
    """
    outfit = _load_owned_outfit_or_404(db, outfit_id, current.id)

    if not outfit.is_public:
        raise HTTPException(status_code=400, detail="not published")

    outfit.is_public = False
    outfit.published_at = None
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    return _to_out(db, outfit)


@router.get("/{outfit_id}/copy-count", response_model=CopyCount, tags=["outfit"])
def get_copy_count(
    outfit_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CopyCount:
    """How many times this outfit has been copied to other wardrobes.

    Only the owner can see this — it's their feedback signal, not
    public data (issue 13's plaza view doesn't expose it). Reads the
    raw count via `SELECT COUNT(*) FROM outfit_copies WHERE
    source_outfit_id = :id`; an outfit with no copies returns
    `{count: 0}` (not 404).

    The count is preserved after unpublish / soft-delete of the source
    outfit (ADR-0001 spirit — copy history is a fact, not a state).
    """
    # Ownership check first so cross-user returns 404 even when the row
    # exists. We deliberately do NOT filter on `is_public` — the count
    # should still answer for un-published outfits.
    _load_owned_outfit_or_404(db, outfit_id, current.id)

    count = db.scalar(
        select(func.count())
        .select_from(OutfitCopy)
        .where(OutfitCopy.source_outfit_id == outfit_id)
    )
    return CopyCount(count=int(count or 0))