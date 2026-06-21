"""Pydantic schemas for the WearRecord module (issue 06 + 11.1).

The `WearRecordOut` shape embeds the resolved outfit fields (name + item
ids + per-item deleted flags) so the history view can render one row
without a second round-trip. When the outfit itself is soft-deleted,
`outfit_name` becomes a placeholder string and `outfit_item_ids` is
empty — the UI uses these signals to render the "该搭配已删除" row.

`outfit_item_deleted` is a parallel list of bools (same length as
`outfit_item_ids`) where `True` means the underlying ClothingItem is
soft-deleted; the UI uses this to render the "该衣物已删除" placeholder
in the 2x2 thumbnail grid.

Issue 11.1 adds `CalendarMonth` / `CalendarDay` for the month-aggregated
view: the response always carries one entry per day in the requested
month (empty days included) so the frontend's month grid never has to
fill gaps itself.
"""
from datetime import date as date_cls, datetime
from typing import List

from pydantic import BaseModel, Field, field_validator

from ..models.enums import Season


class WearRecordCreate(BaseModel):
    """Body for POST /wear-records. ADR-0001: outfit_id is required."""

    outfit_id: str = Field(min_length=1, max_length=36)
    date: date_cls

    @field_validator("date")
    @classmethod
    def _not_in_future(cls, v: date_cls) -> date_cls:
        # The user can mark a past day (with a back-dated correction) but
        # not a future one. Pydantic gives us a `date` already; compare
        # against today in UTC.
        from datetime import date as _date

        if v > _date.today():
            raise ValueError("date must not be in the future")
        return v


class WearRecordOut(BaseModel):
    id: str
    outfit_id: str
    date: date_cls
    created_at: datetime

    # Resolved outfit fields (best-effort; placeholders if the outfit
    # is soft-deleted). Set by the router, not the ORM.
    outfit_name: str
    outfit_item_ids: List[str] = Field(default_factory=list)
    outfit_item_deleted: List[bool] = Field(default_factory=list)
    # Issue 11.4: source outfit's occasion (string, not enum — user-
    # typed values are freeform). Empty when the source outfit is
    # soft-deleted. The "保存为搭配" modal pre-fills this on the
    # occasion chip selector.
    outfit_occasion: str = ""
    # Issue 11.4: source outfit's seasons. Empty when the source outfit
    # is soft-deleted (the UI uses this to default the "保存为搭配"
    # modal's season chips). The frontend could re-derive this from a
    # separate GET /outfits/{id}, but for soft-deleted outfits that
    # endpoint 404s — embedding here keeps the modal openable from
    # every history row.
    outfit_seasons: List[Season] = Field(default_factory=list)


class WearRecordList(BaseModel):
    items: List[WearRecordOut]
    total: int


class CalendarDay(BaseModel):
    """One calendar day cell. `records` is empty when the day has no
    wear records (the frontend always renders the cell regardless)."""

    date: date_cls
    records: List[WearRecordOut] = Field(default_factory=list)


class CalendarMonth(BaseModel):
    """Body for GET /wear-records/calendar?month=YYYY-MM.

    `month` echoes the requested month (canonicalised; a missing or
    invalid query param falls back to the current month on the server
    side, but `month` here always echoes the resolved value so the
    client can sanity-check). `days` is sorted ascending by date and
    contains one entry per day in the month — leap years get 29 Feb,
    February non-leap gets 28.
    """

    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    days: List[CalendarDay]
