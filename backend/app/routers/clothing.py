"""ClothingItem routes: create, list, read, update, image-swap, soft-delete, quick + confirm."""
import uuid
from datetime import date as date_cls
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ClothingCategory, ClothingItem, ClothingSource, ClothingStatus, Season, User
from ..schemas.clothing import (
    ClothingItemConfirm,
    ClothingItemCreate,
    ClothingItemList,
    ClothingItemOut,
    ClothingItemUpdate,
    Message,
)
from ..storage import StorageError, delete_user_image, save_user_image
from ..cv_service import _placeholder_category, _placeholder_color, schedule_cv
from .wear_record import last_worn_for_items

router = APIRouter(prefix="/clothing-items", tags=["clothing"])


# ---------- helpers ----------

def _to_out(
    item: ClothingItem,
    last_worn_at: Optional[date_cls] = None,
) -> ClothingItemOut:
    return ClothingItemOut(
        id=item.id,
        name=item.name,
        category=ClothingCategory(item.category),
        color_primary=item.color_primary,
        color_secondary=item.color_secondary,
        seasons=[Season(s) for s in (item.seasons or [])],
        tags=list(item.tags or []),
        thickness=item.thickness,
        image_url=item.image_url,
        status=ClothingStatus(item.status),
        source=ClothingSource(item.source),
        cv_raw_response=item.cv_raw_response,
        created_at=item.created_at,
        updated_at=item.updated_at,
        deleted_at=item.deleted_at,
        last_worn_at=last_worn_at,
    )


def _parse_seasons(value: str) -> list[Season]:
    """`seasons` arrives as a comma-separated string in multipart form data.
    Example: seasons=spring,summer → ["spring", "summer"].
    """
    parts = [p.strip() for p in value.split(",") if p.strip()]
    try:
        return [Season(p) for p in parts]
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"invalid season value: {e}")


def _parse_tags(value: Optional[str]) -> list[str]:
    if not value:
        return []
    return [t.strip() for t in value.split(",") if t.strip()]


# ---------- create ----------

@router.post(
    "",
    response_model=ClothingItemOut,
    status_code=status.HTTP_201_CREATED,
    tags=["clothing"],
)
async def create_clothing_item(
    name: Optional[str] = Form(default=None),
    category: ClothingCategory = Form(...),
    color_primary: str = Form(...),
    color_secondary: Optional[str] = Form(default=None),
    seasons: str = Form(..., description="comma-separated, e.g. 'spring,summer'"),
    tags: Optional[str] = Form(default=None, description="comma-separated"),
    thickness: int = Form(default=2),
    file: UploadFile = File(...),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemOut:
    # Validate fields up front so the user gets a clear 400 on bad input.
    payload = ClothingItemCreate(
        name=name,
        category=category,
        color_primary=color_primary,
        color_secondary=color_secondary,
        seasons=_parse_seasons(seasons),
        tags=_parse_tags(tags),
        thickness=thickness,
    )

    try:
        image_url, image_hash, _ = await save_user_image(current.id, file)
    except StorageError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Dedupe: same user uploading the same image again returns the existing
    # record instead of creating a second one.
    existing = db.scalar(
        select(ClothingItem).where(
            ClothingItem.user_id == current.id,
            ClothingItem.image_hash == image_hash,
            ClothingItem.deleted_at.is_(None),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"item with this image already exists ({existing.id})",
        )

    item = ClothingItem(
        id=str(uuid.uuid4()),
        user_id=current.id,
        name=payload.name,
        category=payload.category.value,
        color_primary=payload.color_primary,
        color_secondary=payload.color_secondary,
        seasons=[s.value for s in payload.seasons],
        tags=payload.tags,
        thickness=payload.thickness,
        image_url=image_url,
        image_hash=image_hash,
        status=ClothingStatus.CONFIRMED.value,  # manual entry skips CV review
        source=ClothingSource.MANUAL.value,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _to_out(item)


# ---------- list ----------

@router.get("", response_model=ClothingItemList, tags=["clothing"])
def list_clothing_items(
    status_filter: Optional[ClothingStatus] = Query(
        default=ClothingStatus.CONFIRMED,
        alias="status",
        description="Filter by status. Default: confirmed. "
        "Pass `pending` for the CV-confirm inbox.",
    ),
    category: Optional[ClothingCategory] = Query(default=None),
    season: Optional[Season] = Query(default=None),
    color: Optional[str] = Query(default=None, description="matches primary OR secondary"),
    tag: Optional[str] = Query(default=None),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemList:
    stmt = select(ClothingItem).where(
        ClothingItem.user_id == current.id,
        ClothingItem.deleted_at.is_(None),
    )
    if status_filter is not None:
        stmt = stmt.where(ClothingItem.status == status_filter.value)
    if category is not None:
        stmt = stmt.where(ClothingItem.category == category.value)
    if season is not None:
        # `seasons` is a JSON list — SQLite/Postgres both support `JSON_EXTRACT`-style
        # matching via SQLAlchemy's JSON path API.
        stmt = stmt.where(ClothingItem.seasons.contains([season.value]))
    if color is not None:
        stmt = stmt.where(
            (ClothingItem.color_primary == color) | (ClothingItem.color_secondary == color)
        )
    if tag is not None:
        stmt = stmt.where(ClothingItem.tags.contains([tag]))

    stmt = stmt.order_by(ClothingItem.created_at.desc())
    items = list(db.scalars(stmt))
    # Issue 11.3: one batched lookup for all items' last_worn_at. The
    # helper walks the user's outfits in Python (item_ids is JSON) and
    # then one `MAX(date) GROUP BY outfit_id` — no N+1.
    last_worn_map = last_worn_for_items(db, current.id, [i.id for i in items])
    return ClothingItemList(
        items=[_to_out(i, last_worn_at=last_worn_map.get(i.id)) for i in items],
        total=len(items),
    )


# ---------- read one ----------

@router.get("/{item_id}", response_model=ClothingItemOut, tags=["clothing"])
def get_clothing_item(
    item_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemOut:
    item = db.get(ClothingItem, item_id)
    if item is None or item.deleted_at is not None or item.user_id != current.id:
        # 404 also for "not yours" — don't leak the existence of other users' items.
        raise HTTPException(status_code=404, detail="not found")
    # Issue 11.3: the helper is batch-friendly — for a single id it
    # still runs the same one-query plan (1 user-outfits scan + 1
    # MAX(date) group-by).
    last_worn_map = last_worn_for_items(db, current.id, [item.id])
    return _to_out(item, last_worn_at=last_worn_map.get(item.id))


# ---------- update ----------

@router.patch("/{item_id}", response_model=ClothingItemOut, tags=["clothing"])
def update_clothing_item(
    item_id: str,
    payload: ClothingItemUpdate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemOut:
    item = db.get(ClothingItem, item_id)
    if item is None or item.deleted_at is not None or item.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")

    data = payload.model_dump(exclude_unset=True)
    if "seasons" in data and data["seasons"] is not None:
        data["seasons"] = [s.value for s in data["seasons"]]
    for key, value in data.items():
        if key == "category" and value is not None:
            value = value.value
        setattr(item, key, value)
    db.add(item)
    db.commit()
    db.refresh(item)
    last_worn_map = last_worn_for_items(db, current.id, [item.id])
    return _to_out(item, last_worn_at=last_worn_map.get(item.id))


# ---------- image swap ----------

@router.post(
    "/{item_id}/image",
    response_model=ClothingItemOut,
    tags=["clothing"],
)
async def swap_clothing_item_image(
    item_id: str,
    file: UploadFile = File(...),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemOut:
    """Replace an item's image in place (issue 04).

    The item id and `WearRecord` references are preserved — only the file on
    disk changes. Old file is unlinked (best-effort) on success.
    Dedupe: if the new image hash matches another of the user's items,
    returns 409.
    """
    item = db.get(ClothingItem, item_id)
    if item is None or item.deleted_at is not None or item.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")

    try:
        image_url, image_hash, _size = await save_user_image(current.id, file)
    except StorageError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Dedupe against other items (excluding self).
    duplicate = db.scalar(
        select(ClothingItem).where(
            ClothingItem.user_id == current.id,
            ClothingItem.image_hash == image_hash,
            ClothingItem.deleted_at.is_(None),
            ClothingItem.id != item_id,
        )
    )
    if duplicate is not None:
        # Roll back the freshly-written file so we don't leak it.
        delete_user_image(image_url)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"image already used by item ({duplicate.id})",
        )

    old_url = item.image_url
    item.image_url = image_url
    item.image_hash = image_hash
    db.add(item)
    db.commit()
    db.refresh(item)

    delete_user_image(old_url)
    last_worn_map = last_worn_for_items(db, current.id, [item.id])
    return _to_out(item, last_worn_at=last_worn_map.get(item.id))


# ---------- delete (soft) ----------

@router.delete("/{item_id}", response_model=Message, tags=["clothing"])
def delete_clothing_item(
    item_id: str,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Message:
    from datetime import datetime, timezone

    item = db.get(ClothingItem, item_id)
    if item is None or item.deleted_at is not None or item.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")
    item.deleted_at = datetime.now(timezone.utc)
    db.add(item)
    db.commit()
    return Message(message="deleted")


# ---------- quick (CV) create ----------

@router.post(
    "/quick",
    response_model=ClothingItemOut,
    status_code=status.HTTP_201_CREATED,
    tags=["clothing"],
)
async def quick_create_clothing_item(
    file: UploadFile = File(...),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemOut:
    """Photo-First entry: only the image is required.

    Creates a `ClothingItem` with `status=pending` and `source=cv`, then fires
    an async CV task to fill the suggested fields. CV failure does NOT roll
    back the create — the user can still confirm manually.

    Same image-hash dedupe as the manual endpoint.
    """
    try:
        image_url, image_hash, _size, image_bytes = await save_user_image(
            current.id, file, return_bytes=True
        )
    except StorageError as e:
        raise HTTPException(status_code=400, detail=str(e))

    existing = db.scalar(
        select(ClothingItem).where(
            ClothingItem.user_id == current.id,
            ClothingItem.image_hash == image_hash,
            ClothingItem.deleted_at.is_(None),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"item with this image already exists ({existing.id})",
        )

    item = ClothingItem(
        id=str(uuid.uuid4()),
        user_id=current.id,
        name=None,
        category=_placeholder_category(),
        color_primary=_placeholder_color(),
        color_secondary=None,
        seasons=[],
        tags=[],
        thickness=2,
        image_url=image_url,
        image_hash=image_hash,
        status=ClothingStatus.PENDING.value,
        source=ClothingSource.CV.value,
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    # Schedule background CV fill. Bytes are passed by reference; once the
    # task completes they're released by GC. In production we'd want either a
    # real queue (RQ / Celery) or to re-read from disk; this is fine for MVP.
    schedule_cv(item.id, image_bytes, file.filename or "upload")

    return _to_out(item)


# ---------- confirm (CV) ----------

@router.patch(
    "/{item_id}/confirm",
    response_model=ClothingItemOut,
    tags=["clothing"],
)
def confirm_clothing_item(
    item_id: str,
    payload: ClothingItemConfirm,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClothingItemOut:
    """User-reviewed endpoint for CV-detected items.

    Whatever the user does NOT override keeps whatever the CV pipeline
    suggested (or the placeholder if CV failed). Always flips `status` to
    `confirmed`.
    """
    item = db.get(ClothingItem, item_id)
    if item is None or item.deleted_at is not None or item.user_id != current.id:
        raise HTTPException(status_code=404, detail="not found")

    data = payload.model_dump(exclude_unset=True)
    if "seasons" in data and data["seasons"] is not None:
        data["seasons"] = [s.value if hasattr(s, "value") else str(s) for s in data["seasons"]]
    if "category" in data and data["category"] is not None:
        data["category"] = (
            data["category"].value if hasattr(data["category"], "value") else str(data["category"])
        )

    # Reject obviously empty placeholder submissions: a confirm without a
    # category or primary color would silently leave the item unusable.
    final_category = data.get("category", item.category)
    final_color = data.get("color_primary", item.color_primary)
    if not final_category:
        raise HTTPException(status_code=400, detail="category is required to confirm")
    if not final_color:
        raise HTTPException(status_code=400, detail="color_primary is required to confirm")
    final_seasons = data.get("seasons", item.seasons or [])
    if not final_seasons:
        raise HTTPException(status_code=400, detail="seasons must not be empty to confirm")

    # Skip explicit-null overrides on NOT NULL columns so a user typing
    # {"category": null} doesn't blow up the DB constraint.
    _NOT_NULL_FIELDS = {"category", "color_primary"}
    for key, value in data.items():
        if key in _NOT_NULL_FIELDS and value is None:
            continue
        setattr(item, key, value)
    item.status = ClothingStatus.CONFIRMED.value
    db.add(item)
    db.commit()
    db.refresh(item)
    last_worn_map = last_worn_for_items(db, current.id, [item.id])
    return _to_out(item, last_worn_at=last_worn_map.get(item.id))
