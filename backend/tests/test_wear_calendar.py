"""Unit tests for the wear-records calendar endpoint (issue 11.1).

We exercise `_parse_month` directly (it's a pure helper that validates
the `YYYY-MM` query string) and `get_calendar` end-to-end against an
in-memory SQLite db. The endpoint shares the same outfit-snapshot
hydrator as `list_wear_records` (`_hydrate_records`); the list path's
own behaviour is covered by the wear-record integration tests — here
we focus on the month boundary, empty days, and the cross-user 404
protection.
"""
from datetime import date as date_cls

import pytest
from sqlalchemy import select

from app.models import ClothingItem, Outfit, User, WearRecord
from app.routers.wear_record import _parse_month, get_calendar


# ---------- helpers ----------

class _UserFactory:
    def __init__(self, db):
        self.db = db
        self._n = 0

    def __call__(self, **overrides) -> User:
        self._n += 1
        u = User(
            id=overrides.get("id", f"user-{self._n}"),
            email=overrides.get("email", f"u{self._n}@example.test"),
            password_hash="x" * 60,
        )
        self.db.add(u)
        self.db.commit()
        self.db.refresh(u)
        return u


class _ItemFactory:
    def __init__(self, db):
        self.db = db
        self._n = 0

    def __call__(self, user: User, **overrides) -> ClothingItem:
        self._n += 1
        item = ClothingItem(
            id=overrides.get("id", f"item-{user.id}-{self._n}"),
            user_id=user.id,
            name=overrides.get("name", f"item-{self._n}"),
            category=overrides.get("category", "top"),
            color_primary=overrides.get("color_primary", "白"),
            color_secondary=None,
            seasons=overrides.get("seasons", ["spring", "summer"]),
            tags=[],
            thickness=1,
            status="confirmed",
            image_url=overrides.get("image_url", f"/uploads/{self._n}.png"),
            image_hash="x" * 64,
            source="manual",
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item


class _OutfitFactory:
    def __init__(self, db):
        self.db = db
        self._n = 0

    def __call__(self, user: User, item_ids: list[str], **overrides) -> Outfit:
        self._n += 1
        o = Outfit(
            id=overrides.get("id", f"outfit-{user.id}-{self._n}"),
            user_id=user.id,
            name=overrides.get("name", f"outfit-{self._n}"),
            item_ids=item_ids,
            occasion=overrides.get("occasion", "休闲"),
            seasons=overrides.get("seasons", ["spring", "summer"]),
            is_public=False,
        )
        self.db.add(o)
        self.db.commit()
        self.db.refresh(o)
        return o


class _RecordFactory:
    def __init__(self, db):
        self.db = db
        self._n = 0

    def __call__(self, user: User, outfit: Outfit, on: date_cls, **overrides) -> WearRecord:
        self._n += 1
        r = WearRecord(
            id=overrides.get("id", f"rec-{user.id}-{self._n}"),
            user_id=user.id,
            outfit_id=outfit.id,
            date=on,
        )
        self.db.add(r)
        self.db.commit()
        self.db.refresh(r)
        return r


@pytest.fixture
def make_user(db):
    return _UserFactory(db)


@pytest.fixture
def make_item(db):
    return _ItemFactory(db)


@pytest.fixture
def make_outfit(db):
    return _OutfitFactory(db)


@pytest.fixture
def make_record(db):
    return _RecordFactory(db)


# ---------- _parse_month ----------

class TestParseMonth:
    def test_none_returns_current_month(self):
        # Whatever the test runs in, _parse_month(None) should give us
        # the current month in canonical form.
        today = date_cls.today()
        expected = f"{today.year:04d}-{today.month:02d}"
        assert _parse_month(None) == expected

    def test_canonical_form_passes_through(self):
        assert _parse_month("2026-06") == "2026-06"

    def test_non_zero_padded_normalised(self):
        # "2026-6" → "2026-06". strptime accepts both; we re-canonicalise
        # so the response's `month` is always zero-padded.
        assert _parse_month("2026-6") == "2026-06"

    def test_february_leap_year_accepted(self):
        assert _parse_month("2024-02") == "2024-02"

    def test_bad_format_raises_400(self):
        with pytest.raises(Exception) as excinfo:
            _parse_month("2026/06")
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]

    def test_garbage_raises_400(self):
        with pytest.raises(Exception) as excinfo:
            _parse_month("not-a-month")
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]

    def test_out_of_range_month_raises_400(self):
        with pytest.raises(Exception) as excinfo:
            _parse_month("2026-13")
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]


# ---------- get_calendar ----------

class TestGetCalendar:
    def test_returns_one_entry_per_day_in_month(self, db, make_user):
        # User with no records: month is fully empty days.
        u = make_user()
        result = get_calendar(month="2026-06", current=u, db=db)
        assert result.month == "2026-06"
        # June has 30 days.
        assert len(result.days) == 30
        # All days are empty.
        assert all(len(d.records) == 0 for d in result.days)
        # Days are sorted ascending by date.
        dates = [d.date for d in result.days]
        assert dates == sorted(dates)
        assert dates[0] == date_cls(2026, 6, 1)
        assert dates[-1] == date_cls(2026, 6, 30)

    def test_february_non_leap_28_days(self, db, make_user):
        u = make_user()
        result = get_calendar(month="2026-02", current=u, db=db)
        assert len(result.days) == 28

    def test_february_leap_29_days(self, db, make_user):
        u = make_user()
        result = get_calendar(month="2024-02", current=u, db=db)
        assert len(result.days) == 29

    def test_groups_records_by_date_with_outfit_snapshot(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item_a = make_item(u)
        item_b = make_item(u, category="bottom")
        outfit = make_outfit(u, [item_a.id, item_b.id], name="春日便装")

        # Mark 3 wears on different days within June.
        make_record(u, outfit, on=date_cls(2026, 6, 1))
        make_record(u, outfit, on=date_cls(2026, 6, 15))
        make_record(u, outfit, on=date_cls(2026, 6, 15))  # same day, different time
        make_record(u, outfit, on=date_cls(2026, 6, 28))

        result = get_calendar(month="2026-06", current=u, db=db)
        assert len(result.days) == 30

        # Find the days with records.
        by_date = {d.date: d for d in result.days}
        assert len(by_date[date_cls(2026, 6, 1)].records) == 1
        assert len(by_date[date_cls(2026, 6, 15)].records) == 2
        assert len(by_date[date_cls(2026, 6, 28)].records) == 1

        # The outfit snapshot is embedded in each record.
        rec = by_date[date_cls(2026, 6, 1)].records[0]
        assert rec.outfit_name == "春日便装"
        assert rec.outfit_item_ids == [item_a.id, item_b.id]
        assert rec.outfit_item_deleted == [False, False]
        # Issue 11.4: source outfit's occasion + seasons also embed
        # here so the "保存为搭配" modal can pre-fill.
        assert rec.outfit_occasion == "休闲"
        assert rec.outfit_seasons == ["spring", "summer"]

    def test_records_outside_month_excluded(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        # May + July — outside June.
        make_record(u, outfit, on=date_cls(2026, 5, 31))
        make_record(u, outfit, on=date_cls(2026, 7, 1))
        # The one inside June should appear.
        make_record(u, outfit, on=date_cls(2026, 6, 15))

        result = get_calendar(month="2026-06", current=u, db=db)
        nonempty = [d for d in result.days if d.records]
        assert len(nonempty) == 1
        assert nonempty[0].date == date_cls(2026, 6, 15)

    def test_other_users_records_excluded(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        a = make_user()
        b = make_user()
        item_a = make_item(a)
        item_b = make_item(b)
        outfit_a = make_outfit(a, [item_a.id])
        outfit_b = make_outfit(b, [item_b.id])
        make_record(a, outfit_a, on=date_cls(2026, 6, 10))
        make_record(b, outfit_b, on=date_cls(2026, 6, 10))

        # User A's calendar should only see A's record.
        result_a = get_calendar(month="2026-06", current=a, db=db)
        day_a = next(d for d in result_a.days if d.records)
        assert all(r.outfit_id == outfit_a.id for r in day_a.records)

        # User B's calendar should only see B's.
        result_b = get_calendar(month="2026-06", current=b, db=db)
        day_b = next(d for d in result_b.days if d.records)
        assert all(r.outfit_id == outfit_b.id for r in day_b.records)

    def test_soft_deleted_outfit_renders_placeholder(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        from datetime import datetime, timezone

        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id], name="夏日便装")
        make_record(u, outfit, on=date_cls(2026, 6, 10))

        # Soft-delete the outfit. ADR-0001 keeps the wear record intact,
        # so the calendar should still surface it — with the placeholder
        # name + empty item list.
        outfit.deleted_at = datetime.now(timezone.utc)
        db.add(outfit)
        db.commit()

        result = get_calendar(month="2026-06", current=u, db=db)
        day = next(d for d in result.days if d.records)
        assert day.records[0].outfit_name == "该搭配已删除"
        assert day.records[0].outfit_item_ids == []
        assert day.records[0].outfit_item_deleted == []
        # Issue 11.4: soft-deleted source outfit → occasion + seasons
        # empty so the modal pre-fill is safe.
        assert day.records[0].outfit_occasion == ""
        assert day.records[0].outfit_seasons == []

    def test_soft_deleted_item_renders_flag_in_record(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        from datetime import datetime, timezone

        u = make_user()
        item_a = make_item(u)
        item_b = make_item(u, category="bottom")
        outfit = make_outfit(u, [item_a.id, item_b.id])
        make_record(u, outfit, on=date_cls(2026, 6, 10))

        # Soft-delete one item. The wear record keeps the reference,
        # but the calendar surfaces it as a "deleted" slot.
        item_a.deleted_at = datetime.now(timezone.utc)
        db.add(item_a)
        db.commit()

        result = get_calendar(month="2026-06", current=u, db=db)
        day = next(d for d in result.days if d.records)
        rec = day.records[0]
        assert rec.outfit_item_ids == [item_a.id, item_b.id]
        assert rec.outfit_item_deleted == [True, False]

    def test_default_month_is_current(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        today = date_cls.today()
        make_record(u, outfit, on=today)

        result = get_calendar(month=None, current=u, db=db)
        expected_month = f"{today.year:04d}-{today.month:02d}"
        assert result.month == expected_month
        # The record on today should be there.
        day = next(d for d in result.days if d.records)
        assert day.date == today

    def test_bad_month_returns_400(self, db, make_user):
        u = make_user()
        with pytest.raises(Exception) as excinfo:
            get_calendar(month="not-a-month", current=u, db=db)
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]