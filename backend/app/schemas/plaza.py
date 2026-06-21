"""Pydantic schemas for the plaza browse + copy module (issue 13.1).

Privacy stance (enforced by what is *not* in these models): the plaza
response field set contains **no** `user_id`, `created_by`, or owner
email. The owner of a public outfit can see their own outfit in the
plaza, but the response is identical to what every other viewer sees —
there's no field that lets a client distinguish "I'm the author" from
"I'm a viewer". This keeps `PlazaItem` / `PlazaOutfitSummary` /
`PlazaOutfitDetail` minimal and stable.

`copy_count` is the **only** cross-user signal on the plaza (issue
13.1 design choice: popularity is public, ownership is private).
Compare with `OutfitOut.copy_count` (issue 12.1, owner-only on the
edit page) — same number, different audience.
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel

from ..models.enums import ClothingCategory, Season


class PlazaItem(BaseModel):
    """An item as it appears inside a plaza-visible outfit.

    Field set is a strict subset of `ClothingItemOut` (no `status`,
    `source`, `last_worn_at`, `cv_raw_response`, `created_at`,
    `updated_at`, `deleted_at`, `tags`). Author identity is
    intentionally absent — see module docstring.
    """

    id: str
    name: Optional[str]
    category: ClothingCategory
    color_primary: str
    color_secondary: Optional[str]
    image_url: str


class PlazaOutfitSummary(BaseModel):
    """Card shape for the plaza list endpoint.

    `thumbnails` is capped at the first 4 live items (preview only).
    The full list comes from the detail endpoint. `has_more_items` is
    True when `item_count > len(thumbnails)` — the card uses this to
    render a "+N" badge.
    """

    id: str
    name: str
    occasion: str
    seasons: List[Season]
    item_count: int
    thumbnails: List[PlazaItem]
    has_more_items: bool
    published_at: datetime
    # Public, plaza-wide popularity signal (rows in `outfit_copies`
    # for this source outfit). Distinct from the owner-only copy-count
    # endpoint at GET /outfits/{id}/copy-count (issue 12.1).
    copy_count: int


class PlazaList(BaseModel):
    """Paginated list response. `total` reflects the count BEFORE the
    `season` filter is applied (the season filter runs in Python
    after the page fetch, so a fully-season-filtered list may have
    fewer than `total` items on the last page)."""

    items: List[PlazaOutfitSummary]
    page: int
    page_size: int
    total: int


class PlazaOutfitDetail(BaseModel):
    """Full plaza detail. Same field set as the summary, except
    `items` replaces `thumbnails + has_more_items` with the complete
    item list (no cap)."""

    id: str
    name: str
    occasion: str
    seasons: List[Season]
    items: List[PlazaItem]
    published_at: datetime
    copy_count: int


class CopyResult(BaseModel):
    """Body for `POST /plaza/{outfit_id}/copy`.

    `new_item_ids` is the list of `ClothingItem.id` values created in
    the caller's wardrobe (one per item in the source outfit, in the
    same order as `outfit.item_ids`). The caller's wardrobe view
    can refresh on these ids to highlight the new items; the typical
    UX is just "跳到 /wardrobe" after a success toast (issue 13.2).
    """

    source_outfit_id: str
    new_item_ids: List[str]
