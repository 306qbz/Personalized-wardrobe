"""Unit tests for outfit publish / unpublish / copy-count (issue 12.1).

The publish / unpublish endpoints are state transitions, not partial
updates, so this suite focuses on:
  - the visibility flip + `published_at` timestamp semantics
  - the "already published / not published" explicit 400s (no silent
    timestamp overwrite on second publish)
  - the soft-deleted-item guard on publish (no broken outfit on the
    plaza)
  - copy-count: zero by default, rows counted, owner-only access,
    preserved after unpublish

OutfitCopy rows are inserted directly via SQLAlchemy (not via the
plaza browse endpoint — that's issue 13). The table is created by
`Base.metadata.create_all` in `conftest.py`.
"""
from datetime import datetime, timezone

import pytest

from app.models import Outfit, OutfitCopy
from app.routers.outfit import (
    get_copy_count,
    publish_outfit,
    unpublish_outfit,
)


# ---------- helpers ----------

class _UserFactory:
    def __init__(self, db):
        self.db = db
        self._n = 0

    def __call__(self, **overrides):
        self._n += 1
        from app.models import User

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

    def __call__(self, user, **overrides):
        from app.models import ClothingItem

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

    def __call__(self, user, item_ids, **overrides):
        self._n += 1
        o = Outfit(
            id=overrides.get("id", f"outfit-{user.id}-{self._n}"),
            user_id=user.id,
            name=overrides.get("name", f"outfit-{self._n}"),
            item_ids=item_ids,
            occasion=overrides.get("occasion", "休闲"),
            seasons=overrides.get("seasons", ["spring", "summer"]),
            is_public=False,
            published_at=None,
        )
        self.db.add(o)
        self.db.commit()
        self.db.refresh(o)
        return o


@pytest.fixture
def make_user(db):
    return _UserFactory(db)


@pytest.fixture
def make_item(db):
    return _ItemFactory(db)


@pytest.fixture
def make_outfit(db):
    return _OutfitFactory(db)


def _soft_delete(model_obj, db):
    model_obj.deleted_at = datetime.now(timezone.utc)
    db.add(model_obj)
    db.commit()
    db.refresh(model_obj)


# ---------- publish ----------

class TestPublish:
    def test_publish_happy(self, db, make_user, make_item, make_outfit):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])

        before = datetime.now(timezone.utc)
        out = publish_outfit(outfit_id=outfit.id, current=u, db=db)
        after = datetime.now(timezone.utc)

        assert out.is_public is True
        assert out.published_at is not None
        # SQLite round-trip strips the tzinfo (it stores DateTime as a
        # plain string), so re-attach UTC before comparing.
        stamp = out.published_at
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        assert before <= stamp <= after

    def test_publish_already_public_returns_400_and_preserves_timestamp(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])

        first = publish_outfit(outfit_id=outfit.id, current=u, db=db)
        original_ts = first.published_at
        assert original_ts is not None

        # Second publish without unpublish → explicit 400, no silent
        # overwrite of the timestamp. (The user must unpublish first
        # to reset the plaza feed position.)
        with pytest.raises(Exception) as excinfo:
            publish_outfit(outfit_id=outfit.id, current=u, db=db)
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]
        assert "already published" in excinfo.value.detail  # type: ignore[attr-defined]

        # Refresh and check the row's published_at is unchanged.
        db.refresh(outfit)
        assert outfit.published_at == original_ts

    def test_publish_then_unpublish_then_publish_resets_timestamp(
        self, db, make_user, make_item, make_outfit,
    ):
        """First publish stamps t1; unpublish clears it; second publish
        stamps t2 > t1. The user explicitly resets their feed position
        by going through the unpublish cycle.
        """
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])

        first = publish_outfit(outfit_id=outfit.id, current=u, db=db)
        t1 = first.published_at
        assert t1 is not None

        unpublish_outfit(outfit_id=outfit.id, current=u, db=db)
        db.refresh(outfit)
        assert outfit.published_at is None
        assert outfit.is_public is False

        # A small sleep is overkill; just verify the new stamp > old.
        second = publish_outfit(outfit_id=outfit.id, current=u, db=db)
        assert second.published_at is not None
        assert second.published_at >= t1

    def test_publish_soft_deleted_outfit_404(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        _soft_delete(outfit, db)

        with pytest.raises(Exception) as excinfo:
            publish_outfit(outfit_id=outfit.id, current=u, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_publish_cross_user_404(
        self, db, make_user, make_item, make_outfit,
    ):
        a = make_user()
        b = make_user()
        item = make_item(a)
        # B tries to publish A's outfit.
        outfit = make_outfit(a, [item.id])

        with pytest.raises(Exception) as excinfo:
            publish_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]
        # A's outfit is untouched.
        db.refresh(outfit)
        assert outfit.is_public is False

    def test_publish_with_soft_deleted_item_400(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item_a = make_item(u)
        item_b = make_item(u, category="bottom")
        outfit = make_outfit(u, [item_a.id, item_b.id])
        _soft_delete(item_a, db)

        with pytest.raises(Exception) as excinfo:
            publish_outfit(outfit_id=outfit.id, current=u, db=db)
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]
        assert "soft-deleted" in excinfo.value.detail  # type: ignore[attr-defined]
        # The outfit must NOT have been published.
        db.refresh(outfit)
        assert outfit.is_public is False
        assert outfit.published_at is None


# ---------- unpublish ----------

class TestUnpublish:
    def test_unpublish_happy_clears_timestamp(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        publish_outfit(outfit_id=outfit.id, current=u, db=db)

        out = unpublish_outfit(outfit_id=outfit.id, current=u, db=db)
        assert out.is_public is False
        assert out.published_at is None

    def test_unpublish_when_not_published_returns_400(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        # No publish → unpublish should fail loudly, not silently.
        with pytest.raises(Exception) as excinfo:
            unpublish_outfit(outfit_id=outfit.id, current=u, db=db)
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]
        assert "not published" in excinfo.value.detail  # type: ignore[attr-defined]

    def test_unpublish_cross_user_404(
        self, db, make_user, make_item, make_outfit,
    ):
        a = make_user()
        b = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        publish_outfit(outfit_id=outfit.id, current=a, db=db)

        with pytest.raises(Exception) as excinfo:
            unpublish_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]
        # A's outfit is untouched (still public).
        db.refresh(outfit)
        assert outfit.is_public is True


# ---------- copy-count ----------

class TestCopyCount:
    def _make_copy(self, db, source_outfit_id, copier_user_id):
        import uuid as _uuid

        copy = OutfitCopy(
            id=str(_uuid.uuid4()),
            source_outfit_id=source_outfit_id,
            copier_user_id=copier_user_id,
        )
        db.add(copy)
        db.commit()
        return copy

    def test_empty_returns_zero(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        result = get_copy_count(outfit_id=outfit.id, current=u, db=db)
        assert result.count == 0

    def test_counts_rows(
        self, db, make_user, make_item, make_outfit,
    ):
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        for _ in range(3):
            self._make_copy(db, outfit.id, copier_user_id=u.id)
        result = get_copy_count(outfit_id=outfit.id, current=u, db=db)
        assert result.count == 3

    def test_count_preserved_after_unpublish(
        self, db, make_user, make_item, make_outfit,
    ):
        """ADR-0001 spirit: copy history is a fact, not a state.
        Unpublishing clears `is_public` but the rows (and therefore
        the count) survive."""
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        publish_outfit(outfit_id=outfit.id, current=u, db=db)
        self._make_copy(db, outfit.id, copier_user_id=u.id)
        unpublish_outfit(outfit_id=outfit.id, current=u, db=db)

        result = get_copy_count(outfit_id=outfit.id, current=u, db=db)
        assert result.count == 1

    def test_count_cross_user_404(
        self, db, make_user, make_item, make_outfit,
    ):
        a = make_user()
        b = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        self._make_copy(db, outfit.id, copier_user_id=a.id)

        # B can see A's outfit on the plaza (issue 13's view) but
        # cannot see A's copy-count — it's A's private feedback signal.
        with pytest.raises(Exception) as excinfo:
            get_copy_count(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_count_not_filtered_by_visibility(
        self, db, make_user, make_item, make_outfit,
    ):
        """Owner can still query their own count even when the
        outfit has never been published — the count just answers 0.
        """
        u = make_user()
        item = make_item(u)
        outfit = make_outfit(u, [item.id])
        # No publish at all → is_public defaults False. copy-count
        # should still answer (0) — the endpoint doesn't gate on
        # is_public, only on ownership.
        result = get_copy_count(outfit_id=outfit.id, current=u, db=db)
        assert result.count == 0