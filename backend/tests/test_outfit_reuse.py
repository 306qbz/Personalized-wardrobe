"""Unit tests for the from-wear-record outfit endpoint (issue 11.1,
user story 43).

We exercise `create_from_wear_record` directly — the helper signature
matches the FastAPI handler (with `current` + `db` already resolved),
so the unit test is a thin call without a TestClient. Covers:
  - happy path: name/occasion/seasons copied + item_ids cloned
  - 404 cases: missing record, cross-user, soft-deleted source outfit
  - 400 case: source outfit references a now-soft-deleted item
  - 422 case: body validation (empty name, no seasons)
"""
from datetime import date as date_cls, datetime, timezone

import pytest

from app.models import ClothingItem, Outfit, User, WearRecord
from app.routers.outfit import create_from_wear_record
from app.schemas.outfit import FromWearRecordCreate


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

    def __call__(self, user: User, outfit: Outfit, **overrides) -> WearRecord:
        self._n += 1
        r = WearRecord(
            id=overrides.get("id", f"rec-{user.id}-{self._n}"),
            user_id=user.id,
            outfit_id=outfit.id,
            date=overrides.get("date", date_cls.today()),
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


def _payload(**overrides) -> FromWearRecordCreate:
    """Build a valid FromWearRecordCreate with sensible defaults."""
    return FromWearRecordCreate(
        name=overrides.get("name", "保存的搭配"),
        occasion=overrides.get("occasion", "休闲"),
        seasons=overrides.get("seasons", ["spring", "summer"]),
    )


# ---------- happy path ----------

class TestHappyPath:
    def test_creates_new_outfit_with_same_items(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item_a = make_item(u)
        item_b = make_item(u, category="bottom")
        outfit = make_outfit(u, [item_a.id, item_b.id], name="原搭配")
        record = make_record(u, outfit)

        result = create_from_wear_record(
            wear_record_id=record.id,
            payload=_payload(name="复用的搭配", occasion="约会", seasons=["spring"]),
            current=u,
            db=db,
        )

        assert result.id != outfit.id  # new outfit id, not the source
        assert result.name == "复用的搭配"
        assert result.item_ids == [item_a.id, item_b.id]
        assert result.occasion == "约会"
        assert result.seasons == ["spring"]
        assert result.is_public is False
        assert result.wear_count == 0  # a fresh outfit starts at 0

    def test_preserves_deduped_items_in_order(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        items = [make_item(u, category="bottom" if i else "top") for i in range(3)]
        outfit = make_outfit(u, [items[0].id, items[1].id, items[2].id])
        record = make_record(u, outfit)

        result = create_from_wear_record(
            wear_record_id=record.id,
            payload=_payload(),
            current=u,
            db=db,
        )
        assert result.item_ids == [items[0].id, items[1].id, items[2].id]

    def test_new_outfit_is_persisted(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        record = make_record(u, outfit)

        result = create_from_wear_record(
            wear_record_id=record.id,
            payload=_payload(),
            current=u,
            db=db,
        )
        # Re-fetch the new outfit by id; it must exist in the DB.
        from app.models import Outfit as OutfitModel
        stored = db.get(OutfitModel, result.id)
        assert stored is not None
        assert stored.user_id == u.id
        assert stored.deleted_at is None


# ---------- 404 cases ----------

class TestNotFound:
    def test_unknown_wear_record_returns_404(
        self, db, make_user,
    ):
        u = make_user()
        with pytest.raises(Exception) as excinfo:
            create_from_wear_record(
                wear_record_id="does-not-exist",
                payload=_payload(),
                current=u,
                db=db,
            )
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_other_users_record_returns_404(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        a = make_user()
        b = make_user()
        item = make_item(a)
        outfit_a = make_outfit(a, [item.id])
        record_a = make_record(a, outfit_a)

        # User B tries to clone A's record.
        with pytest.raises(Exception) as excinfo:
            create_from_wear_record(
                wear_record_id=record_a.id,
                payload=_payload(),
                current=b,
                db=db,
            )
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_soft_deleted_source_outfit_returns_404(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        record = make_record(u, outfit)

        # Soft-delete the source outfit.
        outfit.deleted_at = datetime.now(timezone.utc)
        db.add(outfit)
        db.commit()

        with pytest.raises(Exception) as excinfo:
            create_from_wear_record(
                wear_record_id=record.id,
                payload=_payload(),
                current=u,
                db=db,
            )
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]


# ---------- 400 cases ----------

class TestBadItems:
    def test_source_outfit_referencing_soft_deleted_item_returns_400(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item_a = make_item(u)
        item_b = make_item(u, category="bottom")
        outfit = make_outfit(u, [item_a.id, item_b.id])
        record = make_record(u, outfit)

        # Soft-delete one of the items after the wear record was created.
        item_a.deleted_at = datetime.now(timezone.utc)
        db.add(item_a)
        db.commit()

        with pytest.raises(Exception) as excinfo:
            create_from_wear_record(
                wear_record_id=record.id,
                payload=_payload(),
                current=u,
                db=db,
            )
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]
        # The detail message should include the bad id.
        assert item_a.id in str(excinfo.value.detail)  # type: ignore[attr-defined]

    def test_empty_item_ids_source_outfit_succeeds_with_empty(
        self, db, make_user, make_outfit, make_record,
    ):
        # Edge case: source outfit has no items (shouldn't happen in
        # practice because the create validator rejects empty, but
        # ensure we don't crash on the historical record).
        u = make_user()
        outfit = make_outfit(u, [])
        record = make_record(u, outfit)

        result = create_from_wear_record(
            wear_record_id=record.id,
            payload=_payload(),
            current=u,
            db=db,
        )
        assert result.item_ids == []


# ---------- 422 (Pydantic body validation) ----------

class TestBodyValidation:
    def test_empty_name_rejected_at_pydantic(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        record = make_record(u, outfit)

        with pytest.raises(Exception):
            # Pydantic raises ValidationError on construction when
            # `min_length=1` fails; the FastAPI handler would convert
            # this to a 422.
            create_from_wear_record(
                wear_record_id=record.id,
                payload=_payload(name=""),
                current=u,
                db=db,
            )

    def test_blank_name_after_strip_rejected(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        record = make_record(u, outfit)

        with pytest.raises(Exception):
            create_from_wear_record(
                wear_record_id=record.id,
                payload=_payload(name="   "),
                current=u,
                db=db,
            )

    def test_empty_seasons_rejected(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        record = make_record(u, outfit)

        with pytest.raises(Exception):
            create_from_wear_record(
                wear_record_id=record.id,
                payload=_payload(seasons=[]),
                current=u,
                db=db,
            )


# ---------- no side-effects on failure ----------

class TestNoSideEffects:
    def test_failed_404_creates_no_outfit(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        make_record(u, outfit)

        # Count outfits before the failed call.
        from sqlalchemy import select, func
        from app.models import Outfit as OutfitModel
        before = db.scalar(
            select(func.count(OutfitModel.id)).where(OutfitModel.user_id == u.id)
        )

        with pytest.raises(Exception):
            create_from_wear_record(
                wear_record_id="does-not-exist",
                payload=_payload(),
                current=u,
                db=db,
            )

        after = db.scalar(
            select(func.count(OutfitModel.id)).where(OutfitModel.user_id == u.id)
        )
        assert before == after

    def test_failed_400_creates_no_outfit(
        self, db, make_user, make_item, make_outfit, make_record,
    ):
        u = make_user()
        item_a = make_item(u)
        item_b = make_item(u, category="bottom")
        outfit = make_outfit(u, [item_a.id, item_b.id])
        record = make_record(u, outfit)

        # Soft-delete one item to trigger the 400.
        item_a.deleted_at = datetime.now(timezone.utc)
        db.add(item_a)
        db.commit()

        from sqlalchemy import select, func
        from app.models import Outfit as OutfitModel
        before = db.scalar(
            select(func.count(OutfitModel.id)).where(OutfitModel.user_id == u.id)
        )

        with pytest.raises(Exception):
            create_from_wear_record(
                wear_record_id=record.id,
                payload=_payload(),
                current=u,
                db=db,
            )

        after = db.scalar(
            select(func.count(OutfitModel.id)).where(OutfitModel.user_id == u.id)
        )
        assert before == after