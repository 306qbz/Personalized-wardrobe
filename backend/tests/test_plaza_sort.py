"""Unit tests for plaza sort param (issue 15.1).

Covers:
  - GET /plaza with no sort (recent default — regression for 13.1)
  - GET /plaza?sort=recent (explicit recent — same as default)
  - GET /plaza?sort=popular orders by 7-day window copy count DESC
  - Tiebreak by `published_at DESC` when counts are equal
  - Copies older than the window are NOT counted
  - Outfits with 0 copies in the window still appear, at the bottom,
    sorted among themselves by `published_at DESC`
  - `total` is sort-independent (no leak from the sort subquery)
  - Popular + occasion filter (SQL) compose
  - Popular + season filter (Python post-fetch) compose
  - Unknown sort value falls through to recent (HTTP-layer 422 is
    FastAPI pattern validation, not the function's job)

`OutfitCopy` rows are inserted directly with backdated `copied_at` to
simulate copies from before the popular-sort window without spinning
up extra users and bypassing the per-user image_hash dedupe. The
test exercises the SQL aggregation; the HTTP copy path is covered by
`test_plaza.py` (13.1).

Time control: not using `freezegun` (project has no precedent). We
backdate `Outfit.published_at` and `OutfitCopy.copied_at` directly in
the test setup; `_set_published_at` and `_add_copy` keep the pattern
tidy.
"""
import uuid
from datetime import datetime, timedelta, timezone

from app.models import Outfit, OutfitCopy
from app.models.enums import Season
from app.routers.outfit import publish_outfit
from app.routers.plaza import (
    PLAZA_SORT_POPULAR,
    PLAZA_SORT_RECENT,
    POPULAR_WINDOW_DAYS,
    _list_plaza_query,
)


# ---------- helpers ----------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _make_user(db, **overrides):
    """Tiny user factory. No cross-file test imports — each file
    owns its own helpers (matches `test_plaza.py`'s pattern)."""
    from app.models import User

    if "id" not in overrides:
        overrides["id"] = f"user-{uuid.uuid4().hex[:8]}"
    if "email" not in overrides:
        overrides["email"] = f"{overrides['id']}@example.test"
    u = User(
        id=overrides["id"],
        email=overrides["email"],
        password_hash="x" * 60,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def _make_item(db, user, **overrides):
    """Tiny item factory. No image bytes written to disk — the plaza
    list endpoint only reads the DB row."""
    from app.models import ClothingItem

    if "id" not in overrides:
        overrides["id"] = f"item-{uuid.uuid4().hex[:8]}"
    item = ClothingItem(
        id=overrides["id"],
        user_id=user.id,
        name=overrides.get("name", "测试衣物"),
        category=overrides.get("category", "top"),
        color_primary=overrides.get("color_primary", "白"),
        seasons=overrides.get("seasons", ["spring", "summer"]),
        tags=overrides.get("tags", []),
        thickness=overrides.get("thickness", 1),
        status="confirmed",
        image_url=overrides.get("image_url", f"/uploads/{user.id}/x.png"),
        image_hash=overrides.get("image_hash", uuid.uuid4().hex),
        source="manual",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def _make_outfit(db, user, item_ids, **overrides):
    """Tiny outfit factory. Defaults to private (publish_outfit sets
    `is_public=True` + `published_at`)."""
    if "id" not in overrides:
        overrides["id"] = f"outfit-{uuid.uuid4().hex[:8]}"
    o = Outfit(
        id=overrides["id"],
        user_id=user.id,
        name=overrides.get("name", "测试搭配"),
        item_ids=item_ids,
        occasion=overrides.get("occasion", "休闲"),
        seasons=overrides.get("seasons", ["spring", "summer"]),
        is_public=overrides.get("is_public", False),
        published_at=overrides.get("published_at"),
    )
    db.add(o)
    db.commit()
    db.refresh(o)
    return o


def _publish(outfit, user, db):
    """Publish via the router so we exercise the real
    `is_public=False→True` transition. The router sets
    `published_at = now(utc)` — we may then backdate it via
    `_set_published_at` for the tiebreak test."""
    return publish_outfit(outfit_id=outfit.id, current=user, db=db)


def _set_published_at(outfit, when, db):
    """Backdate an outfit's `published_at`. SQLite stores the
    timestamp as ISO string and strips tzinfo on round-trip; we
    re-attach UTC after `db.refresh` so subsequent comparisons work
    (same pattern as 12.1's `test_publish_happy`)."""
    outfit.published_at = when
    db.add(outfit)
    db.commit()
    db.refresh(outfit)
    if outfit.published_at is not None and outfit.published_at.tzinfo is None:
        outfit.published_at = outfit.published_at.replace(tzinfo=timezone.utc)


def _add_copy(db, source_outfit, copier, when):
    """Insert an `OutfitCopy` row directly with a backdated `copied_at`.
    Bypasses the per-user image_hash dedupe + rate limit + HTTP layer —
    the unit test only cares about the aggregate count, not the copy
    mechanic (that's 13.1's coverage)."""
    row = OutfitCopy(
        id=f"copy-{uuid.uuid4().hex}",
        source_outfit_id=source_outfit.id,
        copier_user_id=copier.id,
        copied_at=when,
    )
    db.add(row)
    db.commit()
    return row


def list_plaza(
    *,
    db,
    _=None,
    occasion=None,
    season=None,
    sort=PLAZA_SORT_RECENT,
    page=1,
    page_size=20,
):
    """Test-side wrapper around `_list_plaza_query`. Mirrors the
    pattern in `test_plaza.py` (every test file owns its own wrapper)
    and adds the `sort` keyword for the 15.1 cases."""
    if isinstance(season, str):
        season = Season(season)
    return _list_plaza_query(
        db=db,
        viewer=_,
        occasion=occasion,
        season=season,
        sort=sort,
        page=page,
        page_size=page_size,
    )


# ============================================================
# Recent (default + explicit) — regression for 13.1
# ============================================================

class TestPlazaSortRecent:
    def test_default_no_sort_param_is_recent(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        # Three outfits published in known order; backdate to force
        # distinct published_at values (router sets `now(utc)` and
        # SQLite's second-precision makes them collide if we publish
        # back-to-back).
        o_old = _make_outfit(db, u, [item.id], name="old")
        o_mid = _make_outfit(db, u, [item.id], name="mid")
        o_new = _make_outfit(db, u, [item.id], name="new")
        for o in (o_old, o_mid, o_new):
            _publish(o, u, db)
        _set_published_at(o_old, _now() - timedelta(hours=3), db)
        _set_published_at(o_mid, _now() - timedelta(hours=2), db)
        _set_published_at(o_new, _now() - timedelta(hours=1), db)

        res = list_plaza(_=u, db=db)  # no sort param → default recent
        ids = [it.id for it in res.items]
        assert ids == [o_new.id, o_mid.id, o_old.id]

    def test_explicit_recent_matches_default(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        a = _make_outfit(db, u, [item.id], name="a")
        b = _make_outfit(db, u, [item.id], name="b")
        _publish(a, u, db)
        _set_published_at(a, _now() - timedelta(hours=2), db)
        _publish(b, u, db)
        _set_published_at(b, _now() - timedelta(hours=1), db)

        default_res = list_plaza(_=u, db=db)
        explicit_res = list_plaza(_=u, db=db, sort=PLAZA_SORT_RECENT)
        assert [it.id for it in default_res.items] == [
            it.id for it in explicit_res.items
        ]


# ============================================================
# Popular
# ============================================================

class TestPlazaSortPopular:
    def test_orders_by_windowed_count_desc(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        a = _make_outfit(db, u, [item.id], name="A")
        b = _make_outfit(db, u, [item.id], name="B")
        c = _make_outfit(db, u, [item.id], name="C")
        for o in (a, b, c):
            _publish(o, u, db)

        # A: 3 in-window copies; B: 1; C: 0.
        for _ in range(3):
            _add_copy(db, a, _make_user(db), _now())
        _add_copy(db, b, _make_user(db), _now())

        res = list_plaza(_=u, db=db, sort=PLAZA_SORT_POPULAR)
        ids = [it.id for it in res.items]
        assert ids == [a.id, b.id, c.id]

    def test_tiebreak_by_published_at_desc(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        a_older = _make_outfit(db, u, [item.id], name="older")
        a_newer = _make_outfit(db, u, [item.id], name="newer")
        _publish(a_older, u, db)
        _set_published_at(a_older, _now() - timedelta(hours=2), db)
        _publish(a_newer, u, db)
        _set_published_at(a_newer, _now() - timedelta(hours=1), db)

        for _ in range(2):
            _add_copy(db, a_older, _make_user(db), _now())
            _add_copy(db, a_newer, _make_user(db), _now())

        res = list_plaza(_=u, db=db, sort=PLAZA_SORT_POPULAR)
        ids = [it.id for it in res.items]
        # Same count → newer published_at wins.
        assert ids == [a_newer.id, a_older.id]

    def test_excludes_copies_outside_window(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        a = _make_outfit(db, u, [item.id], name="A")
        b = _make_outfit(db, u, [item.id], name="B")
        _publish(a, u, db)
        _publish(b, u, db)

        # A has 3 copies but ALL outside the window. B has 1 in-window
        # copy. Popular sort must rank B above A.
        ancient = _now() - timedelta(days=POPULAR_WINDOW_DAYS + 1)
        for _ in range(3):
            _add_copy(db, a, _make_user(db), ancient)
        _add_copy(db, b, _make_user(db), _now())

        res = list_plaza(_=u, db=db, sort=PLAZA_SORT_POPULAR)
        ids = [it.id for it in res.items]
        assert ids == [b.id, a.id]

    def test_zero_copy_outfits_at_bottom_sorted_by_published_at_desc(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        # A: 1 in-window copy, published 3 days ago.
        # B: 0 copies, published 1 day ago (newer than A).
        # C: 0 copies, published 2 days ago.
        # Popular order: A first (count=1), then B (count=0 newer),
        # then C (count=0 older). The 0-count group is internally
        # sorted by published_at DESC.
        a = _make_outfit(db, u, [item.id], name="A")
        b = _make_outfit(db, u, [item.id], name="B")
        c = _make_outfit(db, u, [item.id], name="C")
        _publish(a, u, db)
        _set_published_at(a, _now() - timedelta(days=3), db)
        _publish(b, u, db)
        _set_published_at(b, _now() - timedelta(days=1), db)
        _publish(c, u, db)
        _set_published_at(c, _now() - timedelta(days=2), db)
        _add_copy(db, a, _make_user(db), _now())

        res = list_plaza(_=u, db=db, sort=PLAZA_SORT_POPULAR)
        ids = [it.id for it in res.items]
        assert ids == [a.id, b.id, c.id]

    def test_total_independent_of_sort(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        for _ in range(3):
            o = _make_outfit(db, u, [item.id])
            _publish(o, u, db)
            _add_copy(db, o, _make_user(db), _now())

        recent = list_plaza(_=u, db=db, sort=PLAZA_SORT_RECENT)
        popular = list_plaza(_=u, db=db, sort=PLAZA_SORT_POPULAR)
        assert recent.total == popular.total == 3

    def test_popular_with_occasion_filter(self, db):
        u = _make_user(db)
        item = _make_item(db, u)
        # Two 上班 outfits (1 copy each), one 休闲 (2 copies).
        # With occasion=上班, only the 2 上班 outfits remain; sort
        # is tiebreak by published_at DESC.
        o_office_old = _make_outfit(
            db, u, [item.id], name="off-old", occasion="上班",
        )
        o_office_new = _make_outfit(
            db, u, [item.id], name="off-new", occasion="上班",
        )
        o_casual = _make_outfit(
            db, u, [item.id], name="casual", occasion="休闲",
        )
        _publish(o_office_old, u, db)
        _set_published_at(o_office_old, _now() - timedelta(hours=2), db)
        _publish(o_office_new, u, db)
        _set_published_at(o_office_new, _now() - timedelta(hours=1), db)
        _publish(o_casual, u, db)
        for o in (o_office_old, o_office_new):
            _add_copy(db, o, _make_user(db), _now())
        for _ in range(2):
            _add_copy(db, o_casual, _make_user(db), _now())

        res = list_plaza(
            _=u, db=db, sort=PLAZA_SORT_POPULAR, occasion="上班",
        )
        ids = [it.id for it in res.items]
        # office_new (count=1, newer) ranks above office_old
        # (count=1, older). casual is filtered out by occasion.
        assert ids == [o_office_new.id, o_office_old.id]

    def test_popular_with_season_filter_post_fetch(self, db):
        u = _make_user(db)
        # Two items with different seasons; two outfits, each tied to
        # one item. We want only the summer outfit to remain after the
        # Python-side season filter.
        item_summer = _make_item(db, u, seasons=["summer"], name="summer-top")
        item_winter = _make_item(db, u, seasons=["winter"], name="winter-top")
        o_summer = _make_outfit(db, u, [item_summer.id], name="summer-outfit")
        o_winter = _make_outfit(db, u, [item_winter.id], name="winter-outfit")
        _publish(o_summer, u, db)
        _publish(o_winter, u, db)
        # Both get 1 in-window copy → tiebreak by published_at DESC.
        _add_copy(db, o_summer, _make_user(db), _now())
        _add_copy(db, o_winter, _make_user(db), _now())
        # Backdate so the winter outfit is older than the summer one
        # — confirms the season filter actually filters (rather than
        # the result being accidental due to publication order).
        _set_published_at(o_summer, _now() - timedelta(hours=1), db)
        _set_published_at(o_winter, _now() - timedelta(hours=2), db)

        res = list_plaza(
            _=u, db=db, sort=PLAZA_SORT_POPULAR, season="summer",
        )
        ids = [it.id for it in res.items]
        assert ids == [o_summer.id]


# ============================================================
# Unknown sort value — falls through to recent (HTTP 422 is FastAPI's job)
# ============================================================

class TestPlazaSortUnknownValue:
    def test_unknown_sort_falls_through_to_recent(self, db):
        """The HTTP-layer 422 is FastAPI's `Query(pattern=...)`
        validation — not the function's contract. The function
        itself trusts the caller and falls through to the recent
        branch for any value that isn't `popular`. This test pins
        that contract so a future refactor doesn't silently start
        rejecting or 500-ing on unknown values at the function
        level (the HTTP path is the right place for the rejection)."""
        u = _make_user(db)
        item = _make_item(db, u)
        o = _make_outfit(db, u, [item.id])
        _publish(o, u, db)

        res = list_plaza(_=u, db=db, sort="bogus")
        # Fall-through → recent → outfit appears.
        assert res.items[0].id == o.id
