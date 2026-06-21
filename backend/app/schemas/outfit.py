"""Pydantic schemas for the Outfit module (issue 05)."""
from datetime import date as date_cls, datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from ..models.enums import Season


class OutfitCreate(BaseModel):
    """Body for POST /outfits.

    `item_ids` is a non-empty list of ClothingItem.id strings. The server
    validates each id exists, belongs to the current user, and is not
    soft-deleted — bad ids surface as 400 with the offending list.
    """

    name: str = Field(min_length=1, max_length=120)
    item_ids: List[str] = Field(min_length=1, max_length=50)
    occasion: str = Field(min_length=1, max_length=64)
    seasons: List[Season] = Field(min_length=1, max_length=4)

    @field_validator("name", "occasion")
    @classmethod
    def _strip(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("must not be blank")
        return s

    @field_validator("item_ids")
    @classmethod
    def _dedupe_preserve_order(cls, v: List[str]) -> List[str]:
        seen: set[str] = set()
        out: List[str] = []
        for x in v:
            if x in seen:
                continue
            seen.add(x)
            out.append(x)
        return out


class OutfitUpdate(BaseModel):
    """Partial update for PATCH /outfits/{id}. Same validation as create."""

    name: Optional[str] = Field(default=None, max_length=120)
    item_ids: Optional[List[str]] = Field(default=None, min_length=1, max_length=50)
    occasion: Optional[str] = Field(default=None, min_length=1, max_length=64)
    seasons: Optional[List[Season]] = Field(default=None, min_length=1, max_length=4)

    @field_validator("item_ids")
    @classmethod
    def _dedupe_preserve_order(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        seen: set[str] = set()
        out: List[str] = []
        for x in v:
            if x in seen:
                continue
            seen.add(x)
            out.append(x)
        return out


class FromWearRecordCreate(BaseModel):
    """Body for POST /outfits/from-wear-record/{id} (issue 11.1,
    user story 43).

    The `item_ids` are NOT in the body — they're copied from the
    referenced wear record's outfit (and re-validated server-side
    against the user's current wardrobe so a soft-deleted item in
    the middle of an old outfit fails the request with 400, rather
    than producing a broken new outfit).

    Same shape as `OutfitCreate` minus the items list: name +
    occasion + seasons. The user picks a new occasion / seasons /
    display name; the items come from history.
    """

    name: str = Field(min_length=1, max_length=120)
    occasion: str = Field(min_length=1, max_length=64)
    seasons: List[Season] = Field(min_length=1, max_length=4)

    @field_validator("name", "occasion")
    @classmethod
    def _strip(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("must not be blank")
        return s


class OutfitOut(BaseModel):
    id: str
    name: str
    item_ids: List[str]
    occasion: str
    seasons: List[Season]
    is_public: bool
    # Reserved for issue 06 (WearRecord): how many wear records reference
    # this outfit. Always 0 until then; the listing endpoint shape is set
    # now so the UI doesn't need a breaking change later.
    wear_count: int = 0
    # Issue 11.3: most-recent date the user wore this outfit. None =
    # never worn. Set by the router via a batched MAX(date) query
    # (the list endpoint computes one query for all outfits, not N+1).
    last_worn_at: Optional[date_cls] = None
    # Issue 12.1: when is_public first flipped to True. None while
    # private. Preserved across subsequent publishes so the plaza feed
    # order is stable (issue 13 sorts by published_at DESC).
    published_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class OutfitList(BaseModel):
    items: List[OutfitOut]
    total: int


class CopyCount(BaseModel):
    """Body for GET /outfits/{id}/copy-count (issue 12.1, user story 51).

    `count` is the number of times this outfit has been copied to other
    users' wardrobes. Only the outfit owner can see this — it's their
    feedback signal, not public data.
    """

    count: int


class MyOccasions(BaseModel):
    """Body for GET /outfits/occasions.

    `fixed` is the system-suggested 5 (never empty); `custom` is the
    user's own occasion values derived from their existing Outfits
    (distinct, sorted, never overlapping with `fixed`).
    """

    fixed: List[str]
    custom: List[str]


class Message(BaseModel):
    message: str