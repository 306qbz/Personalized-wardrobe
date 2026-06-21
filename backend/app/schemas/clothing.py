"""Pydantic schemas for the ClothingItem module."""
from datetime import date as date_cls, datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from ..models.enums import ClothingCategory, ClothingSource, ClothingStatus, Season


class ClothingItemCreate(BaseModel):
    """Form fields for POST /clothing-items. Image is sent separately as
    multipart `file` part; this body is the JSON-equivalent schema.

    Used by both the API and the test suite to validate input shape.
    """

    name: Optional[str] = Field(default=None, max_length=120)
    category: ClothingCategory
    color_primary: str = Field(min_length=1, max_length=16)
    color_secondary: Optional[str] = Field(default=None, max_length=16)
    seasons: List[Season] = Field(min_length=1)
    tags: List[str] = Field(default_factory=list, max_length=20)
    thickness: int = Field(default=2, ge=1, le=3)

    @field_validator("tags")
    @classmethod
    def _strip_empty_tags(cls, v: List[str]) -> List[str]:
        return [t.strip() for t in v if t and t.strip()]


class ClothingItemUpdate(BaseModel):
    """Partial update — all fields optional. Image is NOT updatable here;
    re-uploading creates a new item (the old one is soft-deleted separately)."""

    name: Optional[str] = Field(default=None, max_length=120)
    category: Optional[ClothingCategory] = None
    color_primary: Optional[str] = Field(default=None, min_length=1, max_length=16)
    color_secondary: Optional[str] = Field(default=None, max_length=16)
    seasons: Optional[List[Season]] = Field(default=None, min_length=1)
    tags: Optional[List[str]] = None
    thickness: Optional[int] = Field(default=None, ge=1, le=3)


class ClothingItemOut(BaseModel):
    id: str
    name: Optional[str]
    category: ClothingCategory
    color_primary: str
    color_secondary: Optional[str]
    seasons: List[Season]
    tags: List[str]
    thickness: int
    image_url: str
    status: ClothingStatus
    source: ClothingSource
    # Raw CV payload (provider response, or {"error": "..."} on failure).
    # None for items that never went through CV (e.g. manual entry).
    cv_raw_response: Optional[dict] = None
    created_at: datetime
    updated_at: datetime
    deleted_at: Optional[datetime] = None
    # Issue 11.3: most-recent date the user wore this item, via any
    # outfit that referenced it. None = never worn (or every outfit
    # the item was in has been soft-deleted, which still counts as
    # "worn on that date" — the historical fact stands). Set by the
    # router, not the ORM.
    last_worn_at: Optional[date_cls] = None

    model_config = {"from_attributes": True}


class ClothingItemConfirm(BaseModel):
    """Body for PATCH /clothing-items/{id}/confirm.

    All fields optional — whatever the user doesn't touch keeps whatever the
    CV provider suggested (or the placeholder if CV failed). On success the
    server also flips `status` to `confirmed` and persists `source=CV`.
    """

    name: Optional[str] = Field(default=None, max_length=120)
    category: Optional[ClothingCategory] = None
    color_primary: Optional[str] = Field(default=None, min_length=1, max_length=16)
    color_secondary: Optional[str] = Field(default=None, max_length=16)
    seasons: Optional[List[Season]] = Field(default=None, min_length=1)
    tags: Optional[List[str]] = None
    thickness: Optional[int] = Field(default=None, ge=1, le=3)


class ClothingItemList(BaseModel):
    items: List[ClothingItemOut]
    total: int


class Message(BaseModel):
    message: str
