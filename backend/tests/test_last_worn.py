"""Unit tests for the last-worn batch helpers (issue 11.3).

The two helpers — `last_worn_for_items` and `count_and_last_worn_for_outfits` —
power the new `last_worn_at` field on `ClothingItemOut` and `OutfitOut`.
We hit an in-memory SQLite DB and assert the dict shapes for a few
edge cases (never-worn, single-record, multi-outfit rollup, soft-deleted
outfit still counts per ADR-0001).
"""
from datetime import date as date_cls, datetime, timezone

import pytest

from app.models import ClothingItem, Outfit, User, WearRecord
from app.routers.wear_record import (
    count_and_last_worn_for_outfits,
    last_worn_for_items,
    last_worn_for_outfit,
)


# ---------- fixtures ----------
# The `db` fixture is provided by tests/conftest.py (in-memory SQLite).

def _dt(d: date_cls) -> datetime:
    """date → tz-aware datetime at midnight UTC, for DateTime(timezone=True)
    columns. SQLite doesn't actually enforce tz, but SQLAlchemy coerces."""
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def _make_user(db, uid="u1") -> User:
    u = User(id=uid, email=f"{uid}@x.com", password_hash="x")
    db.add(u)
    db.flush()
    return u


def _make_item(db, owner_id, iid, *, deleted=False) -> ClothingItem:
    it = ClothingItem(
        id=iid,
        user_id=owner_id,
        category="top",
        color_primary="白",
        seasons=["spring"],
        image_url="/x.png",
        image_hash=f"h-{iid}",
        status="confirmed",
        source="manual",
        deleted_at=_dt(date_cls(2020, 1, 1)) if deleted else None,
    )
    db.add(it)
    db.flush()
    return it


def _make_outfit(db, owner_id, oid, item_ids, *, deleted=False) -> Outfit:
    o = Outfit(
        id=oid,
        user_id=owner_id,
        name=f"o-{oid}",
        item_ids=item_ids,
        occasion="work",
        seasons=["spring"],
        deleted_at=_dt(date_cls(2020, 1, 1)) if deleted else None,
    )
    db.add(o)
    db.flush()
    return o


def _make_wear(db, owner_id, oid, d: date_cls) -> WearRecord:
    w = WearRecord(id=f"w-{oid}-{d.isoformat()}", user_id=owner_id, outfit_id=oid, date=d)
    db.add(w)
    db.flush()
    return w


# ---------- last_worn_for_outfit (single) ----------

def test_last_worn_for_outfit_returns_none_when_no_records(db):
    user = _make_user(db)
    _make_outfit(db, user.id, "o1", [])
    assert last_worn_for_outfit(db, user.id, "o1") is None


def test_last_worn_for_outfit_returns_max_date(db):
    user = _make_user(db)
    _make_outfit(db, user.id, "o1", [])
    _make_wear(db, user.id, "o1", date_cls(2025, 1, 10))
    _make_wear(db, user.id, "o1", date_cls(2025, 3, 5))
    _make_wear(db, user.id, "o1", date_cls(2025, 2, 14))
    assert last_worn_for_outfit(db, user.id, "o1") == date_cls(2025, 3, 5)


def test_last_worn_for_outfit_includes_soft_deleted_outfit_records(db):
    """ADR-0001: historical fact stands even after soft-delete."""
    user = _make_user(db)
    _make_outfit(db, user.id, "o1", [], deleted=True)
    _make_wear(db, user.id, "o1", date_cls(2025, 4, 1))
    assert last_worn_for_outfit(db, user.id, "o1") == date_cls(2025, 4, 1)


# ---------- count_and_last_worn_for_outfits (batched) ----------

def test_count_and_last_worn_returns_empty_for_empty_input(db):
    user = _make_user(db)
    assert count_and_last_worn_for_outfits(db, user.id, []) == {}


def test_count_and_last_worn_omits_outfits_with_no_records(db):
    user = _make_user(db)
    _make_outfit(db, user.id, "o1", [])
    _make_outfit(db, user.id, "o2", [])
    _make_wear(db, user.id, "o2", date_cls(2025, 5, 1))
    out = count_and_last_worn_for_outfits(db, user.id, ["o1", "o2"])
    # Absence == (0, None). Callers should treat absence as the default.
    assert "o1" not in out
    assert out["o2"] == (1, date_cls(2025, 5, 1))


def test_count_and_last_worn_aggregates_multiple_records(db):
    user = _make_user(db)
    _make_outfit(db, user.id, "o1", [])
    _make_wear(db, user.id, "o1", date_cls(2025, 6, 1))
    _make_wear(db, user.id, "o1", date_cls(2025, 6, 15))
    _make_wear(db, user.id, "o1", date_cls(2025, 6, 8))
    assert count_and_last_worn_for_outfits(db, user.id, ["o1"])["o1"] == (
        3,
        date_cls(2025, 6, 15),
    )


# ---------- last_worn_for_items (batched, JSON expansion) ----------

def test_last_worn_for_items_empty_input(db):
    user = _make_user(db)
    assert last_worn_for_items(db, user.id, []) == {}


def test_last_worn_for_items_no_outfits_returns_empty(db):
    """Items with no outfit references → never worn → absent from map."""
    user = _make_user(db)
    _make_item(db, user.id, "i1")
    _make_item(db, user.id, "i2")
    assert last_worn_for_items(db, user.id, ["i1", "i2"]) == {}


def test_last_worn_for_items_rolls_up_across_outfits(db):
    """Item appears in two outfits; we return the MAX date across them."""
    user = _make_user(db)
    _make_item(db, user.id, "i1")
    _make_item(db, user.id, "i2")
    _make_item(db, user.id, "i3")
    _make_outfit(db, user.id, "o1", ["i1", "i2"])
    _make_outfit(db, user.id, "o2", ["i1", "i3"])
    _make_wear(db, user.id, "o1", date_cls(2025, 7, 1))
    _make_wear(db, user.id, "o2", date_cls(2025, 8, 1))
    out = last_worn_for_items(db, user.id, ["i1", "i2", "i3"])
    # i1: rollup of o1 + o2 → max
    assert out["i1"] == date_cls(2025, 8, 1)
    # i2: only o1
    assert out["i2"] == date_cls(2025, 7, 1)
    # i3: only o2
    assert out["i3"] == date_cls(2025, 8, 1)


def test_last_worn_for_items_skips_deleted_items_in_picker(db):
    """The batch is computed against the requested ids; deleted items
    still count toward their outfits' MAX. We assert the helper is
    stable when the item is later deleted (issue 11.3 AC: deleted
    items don't make `last_worn_at` appear in the wardrobe list, but
    the helper itself doesn't filter — the list endpoint doesn't pass
    soft-deleted items in the first place)."""
    user = _make_user(db)
    _make_item(db, user.id, "i1", deleted=True)
    _make_outfit(db, user.id, "o1", ["i1"])
    _make_wear(db, user.id, "o1", date_cls(2025, 9, 1))
    # Caller passes the deleted id explicitly; helper returns the date.
    assert last_worn_for_items(db, user.id, ["i1"]) == {"i1": date_cls(2025, 9, 1)}


def test_last_worn_for_items_cross_user_isolation(db):
    """Other user's wear records must not leak into our map."""
    me = _make_user(db, "me")
    them = _make_user(db, "them")
    _make_item(db, me.id, "i1")
    _make_outfit(db, me.id, "o1", ["i1"])
    _make_wear(db, them.id, "o1", date_cls(2025, 10, 1))
    # No record for me → absent.
    assert last_worn_for_items(db, me.id, ["i1"]) == {}