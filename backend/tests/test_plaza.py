"""Unit tests for plaza browse + copy (issue 13.1).

Covers:
  - GET /plaza list: filtering, ordering, pagination, privacy, copy_count
  - GET /plaza/{id}: full-item list, 404 cases, privacy
  - POST /plaza/{id}/copy: happy path, 404/400/429/409, snapshot semantics,
    no-deletion-of-source, image-hash dedupe within + across users
  - storage.copy_image_bytes: URL validation, traversal protection,
    missing-file handling, byte-level copy semantics

OutfitCopy rows are inserted directly via SQLAlchemy for the rate-limit
test (seed 30 rows, then call the endpoint for the 31st). Otherwise
the table is exercised via `copy_plaza_outfit`.

The image-storage tests need a real on-disk filesystem (the helper
reads bytes via `Path.read_bytes`), so we monkey-patch `UPLOAD_ROOT`
to a `tmp_path` fixture for those tests. Other tests still rely on
the default in-memory UPLOAD_ROOT — they only exercise the SQL layer.
"""
import hashlib
import uuid
from datetime import datetime, timezone

import pytest

from app.models import ClothingItem, Outfit, OutfitCopy
from app.routers.outfit import publish_outfit
from app.routers.plaza import (
    MAX_COPIES_PER_DAY,
    _list_plaza_query,
    copy_plaza_outfit,
    get_plaza_outfit,
)
from app.models.enums import Season
from app.storage import StorageError, copy_image_bytes


# ---------- test image bytes ----------

# 1×1 transparent PNG. Small enough to fit in any storage cap and
# deterministic across runs (used as the byte payload for every test
# image we write to disk).
PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a"          # PNG signature
    "0000000d49484452"          # IHDR length + tag
    "0000000100000001"          # 1×1
    "08060000001f15c489"        # 8-bit RGBA, no interlace, CRC
    "0000000d4944415478da63"    # IDAT length + tag + zlib header
    "6000000000050001c2f9b5"    # zlib stream + adler32 prefix
    "87000000"
    "0000000049454e44ae426082"  # IEND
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
    """Creates a ClothingItem row. Does NOT write any bytes to disk —
    tests that need real files use `_FileFactory` and patch the
    item's `image_url` after creation.
    """

    def __init__(self, db):
        self.db = db
        self._n = 0

    def __call__(self, user, **overrides):
        self._n += 1
        # Distinct image_hash per item so dedupe tests don't collide
        # by accident. 64 hex chars; repeated `_n` is fine because
        # the user-id prefix differentiates them in any keyed lookup.
        default_hash = f"{self._n:064x}"
        item = ClothingItem(
            id=overrides.get("id", f"item-{user.id}-{self._n}"),
            user_id=user.id,
            name=overrides.get("name", f"item-{self._n}"),
            category=overrides.get("category", "top"),
            color_primary=overrides.get("color_primary", "白"),
            color_secondary=overrides.get("color_secondary"),
            seasons=overrides.get("seasons", ["spring", "summer"]),
            tags=overrides.get("tags", []),
            thickness=overrides.get("thickness", 1),
            status="confirmed",
            image_url=overrides.get(
                "image_url", f"/uploads/{user.id}/{self._n}.png"
            ),
            image_hash=overrides.get("image_hash", default_hash),
            source="manual",
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item


class _FileFactory:
    """Writes `PNG_BYTES` to a per-user uploads directory and returns
    `(public_url, sha256_hex)` — the URL plus the real sha256 of the
    bytes on disk. Tests use the URL for the ClothingItem's
    `image_url` and the hash for `image_hash` so the source row's
    hash matches what `copy_image_bytes` recomputes when it copies
    the file (the production flow is identical: `save_user_image`
    writes the file + records the sha256 on the row).
    """

    def __init__(self, uploads_root):
        self.root = uploads_root
        self._n = 0

    def __call__(self, user_id):
        self._n += 1
        user_dir = self.root / user_id
        user_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"img-{self._n}.png"
        target = user_dir / file_name
        target.write_bytes(PNG_BYTES)
        url = f"/uploads/{user_id}/{file_name}"
        sha = hashlib.sha256(PNG_BYTES).hexdigest()
        return url, sha


class _OutfitFactory:
    """Creates an Outfit row. Defaults to private (matches the publish
    endpoint's pre-state)."""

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
            is_public=overrides.get("is_public", False),
            published_at=overrides.get("published_at", None),
        )
        self.db.add(o)
        self.db.commit()
        self.db.refresh(o)
        return o


def _publish(outfit, user, db):
    """Publish `outfit` via the router so we exercise the real
    timestamp semantics (False→True transition only)."""
    return publish_outfit(outfit_id=outfit.id, current=user, db=db)


@pytest.fixture
def make_user(db):
    return _UserFactory(db)


@pytest.fixture
def make_item(db):
    return _ItemFactory(db)


@pytest.fixture
def make_outfit(db):
    return _OutfitFactory(db)


def list_plaza(
    *, db, _=None, occasion=None, season=None, sort="recent",
    page=1, page_size=20,
):
    """Test-side wrapper around `_list_plaza_query`. Takes plain
    Python types (no FastAPI `Query()` / `Depends()`) and accepts the
    auth user as `_` to mirror the router function's "unused" parameter
    name, so existing call sites like `list_plaza(_=viewer, db=db)`
    keep working. Defaults match the production router (no filters,
    sort=recent, page 1, size 20).

    Issue 15.1: `sort` keyword added. Default `"recent"` preserves
    the 13.1 behaviour byte-for-byte; the new `"popular"` mode lives
    in `test_plaza_sort.py`."""
    if isinstance(season, str):
        # Tests naturally pass strings like "spring"; `_list_plaza_query`
        # expects `Season`. Convert so the function's `season.value`
        # attribute lookup works.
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


@pytest.fixture
def uploads_root(tmp_path, monkeypatch):
    """Replace `app.storage.UPLOAD_ROOT` with `tmp_path` so each test
    starts with an empty upload directory. The patched attribute is
    what `copy_image_bytes` resolves at call time (Python attribute
    lookup), so this is sufficient — no need to re-import."""
    import app.storage as storage

    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def make_file(uploads_root):
    return _FileFactory(uploads_root)


def _soft_delete(model_obj, db):
    model_obj.deleted_at = datetime.now(timezone.utc)
    db.add(model_obj)
    db.commit()
    db.refresh(model_obj)


# ============================================================
# storage.copy_image_bytes — small, focused section
# ============================================================

class TestCopyImageBytes:
    def test_happy_copies_bytes_and_returns_hash(self, uploads_root):
        src = uploads_root / "alice" / "src.png"
        src.parent.mkdir(parents=True)
        src.write_bytes(PNG_BYTES)

        new_url, new_hash, size = copy_image_bytes("bob", "/uploads/alice/src.png")

        # New URL is under bob's directory with a fresh uuid + the
        # source extension preserved.
        assert new_url.startswith("/uploads/bob/")
        assert new_url.endswith(".png")
        # Hash matches source (byte-level copy).
        import hashlib
        assert new_hash == hashlib.sha256(PNG_BYTES).hexdigest()
        assert size == len(PNG_BYTES)
        # File actually exists at the new URL.
        rel = new_url[len("/uploads/"):]
        assert (uploads_root / rel).is_file()
        # Original source untouched.
        assert src.is_file()
        assert src.read_bytes() == PNG_BYTES

    def test_url_must_start_with_uploads_prefix(self, uploads_root):
        with pytest.raises(StorageError) as excinfo:
            copy_image_bytes("bob", f"{uploads_root}/alice/src.png")
        assert "must start with /uploads/" in str(excinfo.value)

    def test_empty_url_raises(self, uploads_root):
        with pytest.raises(StorageError):
            copy_image_bytes("bob", "")

    def test_traversal_attack_blocked(self, uploads_root):
        # `/uploads/../etc/passwd` resolves outside UPLOAD_ROOT and
        # must raise, not touch the filesystem.
        with pytest.raises(StorageError) as excinfo:
            copy_image_bytes("bob", "/uploads/../etc/passwd")
        assert "escapes uploads root" in str(excinfo.value)

    def test_missing_source_file_raises(self, uploads_root):
        with pytest.raises(StorageError) as excinfo:
            copy_image_bytes("bob", "/uploads/alice/does-not-exist.png")
        assert "source image not found" in str(excinfo.value)


# ============================================================
# GET /plaza list
# ============================================================

class TestPlazaList:
    def test_returns_only_public_outfits(self, db, make_user, make_item, make_outfit):
        a = make_user()
        b = make_user()
        item_a = make_item(a)
        item_b = make_item(b)
        o_pub = make_outfit(a, [item_a.id])
        o_priv = make_outfit(b, [item_b.id])
        _publish(o_pub, a, db)
        # b's outfit stays private (no publish call).

        res = list_plaza(_=a, db=db)
        ids = [x.id for x in res.items]
        assert o_pub.id in ids
        assert o_priv.id not in ids
        assert res.total == 1

    def test_orders_by_published_at_desc(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        i_a = make_item(a)
        i_b = make_item(a)
        o1 = make_outfit(a, [i_a.id], name="first")
        o2 = make_outfit(a, [i_b.id], name="second")
        # Publish in order so o1 has the older timestamp.
        _publish(o1, a, db)
        _publish(o2, a, db)

        res = list_plaza(_=viewer, db=db)
        # The most-recently-published (o2) should appear first.
        assert [x.id for x in res.items] == [o2.id, o1.id]

    def test_excludes_soft_deleted(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        _publish(outfit, a, db)
        _soft_delete(outfit, db)

        res = list_plaza(_=viewer, db=db)
        assert all(x.id != outfit.id for x in res.items)
        assert res.total == 0

    def test_filters_by_occasion(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        i_a = make_item(a)
        i_b = make_item(a)
        o_casual = make_outfit(a, [i_a.id], occasion="休闲")
        o_work = make_outfit(a, [i_b.id], occasion="上班")
        _publish(o_casual, a, db)
        _publish(o_work, a, db)

        res = list_plaza(occasion="休闲", _=viewer, db=db)
        ids = [x.id for x in res.items]
        assert o_casual.id in ids
        assert o_work.id not in ids

    def test_filters_by_season(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        i_spring = make_item(a, seasons=["spring"])
        i_winter = make_item(a, seasons=["winter"])
        o_spring = make_outfit(a, [i_spring.id])
        o_winter = make_outfit(a, [i_winter.id])
        _publish(o_spring, a, db)
        _publish(o_winter, a, db)

        res = list_plaza(season="spring", _=viewer, db=db)
        ids = [x.id for x in res.items]
        assert o_spring.id in ids
        assert o_winter.id not in ids

    def test_thumbnails_capped_at_four_with_has_more(
        self, db, make_user, make_item, make_outfit,
    ):
        a = make_user()
        viewer = make_user()
        items = [make_item(a) for _ in range(5)]
        outfit = make_outfit(a, [i.id for i in items])
        _publish(outfit, a, db)

        res = list_plaza(_=viewer, db=db)
        card = next(x for x in res.items if x.id == outfit.id)
        assert card.item_count == 5
        assert len(card.thumbnails) == 4
        assert card.has_more_items is True

    def test_thumbnails_all_when_under_four(
        self, db, make_user, make_item, make_outfit,
    ):
        a = make_user()
        viewer = make_user()
        items = [make_item(a) for _ in range(2)]
        outfit = make_outfit(a, [i.id for i in items])
        _publish(outfit, a, db)

        res = list_plaza(_=viewer, db=db)
        card = next(x for x in res.items if x.id == outfit.id)
        assert card.item_count == 2
        assert len(card.thumbnails) == 2
        assert card.has_more_items is False

    def test_pagination(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        items = [make_item(a) for _ in range(3)]
        outfits = []
        for it in items:
            o = make_outfit(a, [it.id])
            _publish(o, a, db)
            outfits.append(o)

        # Page 1 with page_size=2 → 2 items, total=3.
        p1 = list_plaza(page=1, page_size=2, _=viewer, db=db)
        assert p1.total == 3
        assert len(p1.items) == 2

        # Page 2 with page_size=2 → 1 item, total=3.
        p2 = list_plaza(page=2, page_size=2, _=viewer, db=db)
        assert p2.total == 3
        assert len(p2.items) == 1

        # Combined they cover all three outfits.
        seen = {x.id for x in p1.items} | {x.id for x in p2.items}
        assert seen == {o.id for o in outfits}

    def test_response_no_user_id(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        _publish(outfit, a, db)

        res = list_plaza(_=viewer, db=db)
        card = res.items[0]
        # Privacy-first: no author-identity fields on the summary or
        # its nested PlazaItem.
        forbidden = {"user_id", "created_by", "owner_id", "owner_email"}
        assert forbidden.isdisjoint(card.model_dump().keys())
        thumb = card.thumbnails[0]
        assert forbidden.isdisjoint(thumb.model_dump().keys())

    def test_response_has_copy_count(self, db, make_user, make_item, make_outfit):
        a = make_user()
        b = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        _publish(outfit, a, db)

        # Two OutfitCopy rows attributed to b → plaza sees copy_count=2.
        for _ in range(2):
            db.add(
                OutfitCopy(
                    id=str(uuid.uuid4()),
                    source_outfit_id=outfit.id,
                    copier_user_id=b.id,
                )
            )
        db.commit()

        viewer = make_user()
        res = list_plaza(_=viewer, db=db)
        card = next(x for x in res.items if x.id == outfit.id)
        assert card.copy_count == 2

    def test_owner_sees_own_outfit_in_plaza(self, db, make_user, make_item, make_outfit):
        a = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        _publish(outfit, a, db)

        # a (the owner) queries plaza — they see their own outfit.
        res = list_plaza(_=a, db=db)
        assert any(x.id == outfit.id for x in res.items)


# ============================================================
# GET /plaza/{outfit_id} detail
# ============================================================

class TestPlazaDetail:
    def test_detail_returns_full_item_list(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        items = [make_item(a) for _ in range(5)]
        outfit = make_outfit(a, [i.id for i in items])
        _publish(outfit, a, db)

        res = get_plaza_outfit(outfit_id=outfit.id, _=viewer, db=db)
        assert res.id == outfit.id
        assert len(res.items) == 5
        assert res.copy_count == 0
        assert res.published_at is not None

    def test_detail_404_private(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        # No publish → still private.

        with pytest.raises(Exception) as excinfo:
            get_plaza_outfit(outfit_id=outfit.id, _=viewer, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_detail_404_soft_deleted(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        _publish(outfit, a, db)
        _soft_delete(outfit, db)

        with pytest.raises(Exception) as excinfo:
            get_plaza_outfit(outfit_id=outfit.id, _=viewer, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_detail_404_nonexistent(self, db, make_user):
        viewer = make_user()
        with pytest.raises(Exception) as excinfo:
            get_plaza_outfit(outfit_id="does-not-exist", _=viewer, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_detail_no_owner_identity(self, db, make_user, make_item, make_outfit):
        a = make_user()
        viewer = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        _publish(outfit, a, db)

        res = get_plaza_outfit(outfit_id=outfit.id, _=viewer, db=db)
        forbidden = {"user_id", "created_by", "owner_id", "owner_email"}
        assert forbidden.isdisjoint(res.model_dump().keys())
        for it in res.items:
            assert forbidden.isdisjoint(it.model_dump().keys())


# ============================================================
# POST /plaza/{outfit_id}/copy
# ============================================================

class TestPlazaCopy:
    def test_copy_happy_creates_new_items(
        self, db, make_user, make_item, make_outfit, make_file, uploads_root,
    ):
        a = make_user()
        b = make_user()
        # Two source items, each backed by a real on-disk file.
        url_a, sha_a = make_file(a.id)
        url_b, sha_b = make_file(a.id)
        src_a = make_item(a, image_url=url_a, image_hash=sha_a)
        src_b = make_item(a, image_url=url_b, category="bottom", image_hash=sha_b)
        outfit = make_outfit(a, [src_a.id, src_b.id])
        _publish(outfit, a, db)

        before_b_count = len(
            db.query(ClothingItem).filter(ClothingItem.user_id == b.id).all()
        )

        result = copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        assert result.source_outfit_id == outfit.id
        assert len(result.new_item_ids) == 2

        # B's wardrobe now has `before + 2` confirmed items.
        b_items = (
            db.query(ClothingItem)
            .filter(ClothingItem.user_id == b.id)
            .all()
        )
        assert len(b_items) == before_b_count + 2
        for it in b_items:
            assert it.status == "confirmed"
            assert it.source == "copied"
            # Field-by-field snapshot from the source.
            src_match = src_a if it.category == src_a.category else src_b
            assert it.name == src_match.name
            assert it.color_primary == src_match.color_primary
            assert it.seasons == src_match.seasons
            assert it.thickness == src_match.thickness
            assert it.image_hash == src_match.image_hash
            # Image file is now under b's uploads directory.
            assert it.image_url.startswith(f"/uploads/{b.id}/")

        # Source items under a/ are untouched.
        assert (uploads_root / a.id).is_dir()
        for it in (src_a, src_b):
            rel = it.image_url[len("/uploads/"):]
            assert (uploads_root / rel).is_file()

    def test_copy_writes_outfit_copy_row(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        a = make_user()
        b = make_user()
        url, sha_url = make_file(a.id)
        src = make_item(a, image_url=url, image_hash=sha_url)
        outfit = make_outfit(a, [src.id])
        _publish(outfit, a, db)

        copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)

        rows = (
            db.query(OutfitCopy)
            .filter(
                OutfitCopy.source_outfit_id == outfit.id,
                OutfitCopy.copier_user_id == b.id,
            )
            .all()
        )
        assert len(rows) == 1

    def test_copy_increments_source_copy_count(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        a = make_user()
        b = make_user()
        viewer = make_user()
        url, sha_url = make_file(a.id)
        src = make_item(a, image_url=url, image_hash=sha_url)
        outfit = make_outfit(a, [src.id])
        _publish(outfit, a, db)

        copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)

        # Plaza list + detail both see copy_count=1.
        listing = next(
            x for x in list_plaza(_=viewer, db=db).items if x.id == outfit.id
        )
        assert listing.copy_count == 1
        detail = get_plaza_outfit(outfit_id=outfit.id, _=viewer, db=db)
        assert detail.copy_count == 1

    def test_copy_404_private(
        self, db, make_user, make_item, make_outfit,
    ):
        a = make_user()
        b = make_user()
        item = make_item(a)
        outfit = make_outfit(a, [item.id])
        # No publish.

        with pytest.raises(Exception) as excinfo:
            copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_copy_404_soft_deleted(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        a = make_user()
        b = make_user()
        url, sha_url = make_file(a.id)
        src = make_item(a, image_url=url, image_hash=sha_url)
        outfit = make_outfit(a, [src.id])
        _publish(outfit, a, db)
        _soft_delete(outfit, db)

        with pytest.raises(Exception) as excinfo:
            copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 404  # type: ignore[attr-defined]

    def test_copy_400_with_soft_deleted_item(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        a = make_user()
        b = make_user()
        url_a, sha_a = make_file(a.id)
        url_b, sha_b = make_file(a.id)
        src_a = make_item(a, image_url=url_a, image_hash=sha_a)
        src_b = make_item(a, image_url=url_b, category="bottom", image_hash=sha_b)
        outfit = make_outfit(a, [src_a.id, src_b.id])
        _publish(outfit, a, db)
        # Soft-delete one item after publish — the outfit is still
        # public, but its `item_ids` no longer resolves.
        _soft_delete(src_b, db)

        with pytest.raises(Exception) as excinfo:
            copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 400  # type: ignore[attr-defined]
        assert "soft-deleted" in excinfo.value.detail  # type: ignore[attr-defined]
        # No partial copy.
        b_items = (
            db.query(ClothingItem)
            .filter(ClothingItem.user_id == b.id)
            .all()
        )
        assert b_items == []

    def test_copy_429_after_daily_limit(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        """Seed `MAX_COPIES_PER_DAY` OutfitCopy rows for the copier
        (copied_at = today UTC), then verify the next copy returns 429."""
        a = make_user()
        b = make_user()
        url, sha_url = make_file(a.id)
        src = make_item(a, image_url=url, image_hash=sha_url)
        outfit = make_outfit(a, [src.id])
        _publish(outfit, a, db)

        # Seed 30 OutfitCopy rows attributed to b with copied_at
        # inside today's UTC window. The router only counts rows
        # where `copied_at >= today_utc`, so direct DB seeding is
        # enough — we don't have to go through the API.
        today_utc = datetime.combine(
            datetime.now(timezone.utc).date(),
            datetime.min.time(),
            tzinfo=timezone.utc,
        )
        for _ in range(MAX_COPIES_PER_DAY):
            db.add(
                OutfitCopy(
                    id=str(uuid.uuid4()),
                    source_outfit_id=outfit.id,
                    copier_user_id=b.id,
                    copied_at=today_utc,
                )
            )
        db.commit()

        with pytest.raises(Exception) as excinfo:
            copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 429  # type: ignore[attr-defined]
        assert "limit" in excinfo.value.detail  # type: ignore[attr-defined]

    def test_copy_409_image_hash_collision(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        a = make_user()
        b = make_user()
        url_a, sha_a = make_file(a.id)
        url_b, sha_b = make_file(a.id)
        src_a = make_item(a, image_url=url_a, image_hash=sha_a)
        src_b = make_item(a, image_url=url_b, category="bottom", image_hash=sha_b)
        outfit = make_outfit(a, [src_a.id, src_b.id])
        _publish(outfit, a, db)

        # B already owns an item with src_a's image_hash (uploaded
        # manually before the copy). The copy must refuse, listing
        # the conflicting source item id.
        pre_existing = make_item(
            b,
            image_url=f"/uploads/{b.id}/preexisting.png",
            image_hash=src_a.image_hash,
        )
        _ = pre_existing  # make_item persists; we just need it in DB

        with pytest.raises(Exception) as excinfo:
            copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        assert excinfo.value.status_code == 409  # type: ignore[attr-defined]
        detail = excinfo.value.detail  # type: ignore[attr-defined]
        assert "already in wardrobe" in detail
        assert src_a.id in detail
        # Transactional rollback: no new items for b, no OutfitCopy row.
        b_items = (
            db.query(ClothingItem)
            .filter(ClothingItem.user_id == b.id)
            .all()
        )
        # Only the pre-existing item remains.
        assert len(b_items) == 1
        copy_rows = (
            db.query(OutfitCopy)
            .filter(OutfitCopy.copier_user_id == b.id)
            .all()
        )
        assert copy_rows == []

    def test_copy_is_snapshot_author_changes_after_copy(
        self, db, make_user, make_item, make_outfit, make_file,
    ):
        """After B copies A's outfit, A's subsequent edits to the
        source outfit must NOT affect B's copied items.
        """
        a = make_user()
        b = make_user()
        url, sha_url = make_file(a.id)
        src = make_item(a, image_url=url, image_hash=sha_url)
        outfit = make_outfit(a, [src.id], name="original name")
        _publish(outfit, a, db)

        result = copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)
        b_item = db.get(ClothingItem, result.new_item_ids[0])

        # A mutates the source outfit (and the source item) — B's copy
        # must be untouched.
        outfit.name = "renamed by author"
        src.name = "renamed source"
        src.color_primary = "黑"
        db.add(outfit)
        db.add(src)
        db.commit()

        db.refresh(b_item)
        assert b_item.name == "item-1"  # original name from the source
        assert b_item.color_primary == "白"
        # And the outfit name on the source has indeed changed.
        db.refresh(outfit)
        assert outfit.name == "renamed by author"

    def test_copy_does_not_affect_original_user_storage(
        self, db, make_user, make_item, make_outfit, make_file, uploads_root,
    ):
        """After a successful copy, A's uploads directory has exactly
        the same files it had before — no deletions, no modifications.
        """
        a = make_user()
        b = make_user()
        url_a, sha_a = make_file(a.id)
        url_b, sha_b = make_file(a.id)
        src_a = make_item(a, image_url=url_a, image_hash=sha_a)
        src_b = make_item(a, image_url=url_b, category="bottom", image_hash=sha_b)
        outfit = make_outfit(a, [src_a.id, src_b.id])
        _publish(outfit, a, db)

        # Snapshot A's uploads dir.
        before = sorted(
            (uploads_root / a.id).iterdir(),
            key=lambda p: p.name,
        )
        before_hashes = [p.read_bytes() for p in before]

        copy_plaza_outfit(outfit_id=outfit.id, current=b, db=db)

        after = sorted(
            (uploads_root / a.id).iterdir(),
            key=lambda p: p.name,
        )
        after_hashes = [p.read_bytes() for p in after]
        assert before_hashes == after_hashes
