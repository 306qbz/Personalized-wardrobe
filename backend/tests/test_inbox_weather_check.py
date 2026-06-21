"""Unit tests for the inbox weather-check (issue 10.2).

We exercise `_maybe_create_alert` directly — the helper is pure
given a `current` user, a session, and the global weather provider
(which the test seam can swap). The full HTTP round-trip is
covered by the E2E in `e2e/weather-alert.spec.ts`; here we focus on
the rate limit, the threshold, the first-observation branch, and
the disabled-flag short-circuit.

The provider is swapped via the same `monkeypatch.setattr` seam
used in `test_orchestrator_weather.py`. The cache is cleared
between tests so a cached value from a previous test doesn't leak.

The 10.3 slice adds a "candidate_json attached to the alert" check
at the bottom — it depends on the same `_maybe_create_alert` helper
plus a small wardrobe seed, and shares the provider-swap + cache
fixtures above.
"""
import pytest
from datetime import datetime, timezone
from sqlalchemy import select

from app.models import ClothingItem, User, WeatherAlert
from app.routers import inbox as inbox_mod
from app.routers.inbox import _mark_alert_read, _maybe_create_alert
from app.weather.cache import weather_cache


# ---------- helpers ----------

class _StaticProvider:
    def __init__(self, value):
        self._value = value

    def get_current_temperature(self, lat, lon):
        return self._value


@pytest.fixture(autouse=True)
def _clear_cache():
    weather_cache.clear()
    yield
    weather_cache.clear()


@pytest.fixture
def patch_provider(monkeypatch):
    def _patch(value):
        provider = _StaticProvider(value)
        monkeypatch.setattr(inbox_mod, "weather_provider", lambda: provider)
        return provider

    return _patch


@pytest.fixture
def make_user(db):
    """Insert a fresh user and return it. Avoids the bcrypt cost of
    going through the registration router just to get a User row."""
    from app.models.enums import Season

    def _make(**overrides):
        u = User(
            id=f"user-{overrides.get('email', 'u')}",
            email=overrides.get("email", f"{id(object())}@example.test"),
            password_hash="x" * 60,
            weather_alert_enabled=overrides.get("weather_alert_enabled", True),
            last_known_lat=overrides.get("last_known_lat", 31.2),
            last_known_lon=overrides.get("last_known_lon", 121.5),
            last_temp_baseline=overrides.get("last_temp_baseline", None),
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        return u

    return _make


@pytest.fixture
def make_item(db):
    """Insert a minimal confirmed, non-deleted ClothingItem. The
    10.3 candidate-attachment tests need at least one eligible item
    per required category (top / bottom / shoe) for the recommender
    to produce a candidate; the caller decides which to seed."""
    import uuid as uuid_mod

    def _make(user: User, **overrides):
        item = ClothingItem(
            id=overrides.get("id", str(uuid_mod.uuid4())),
            user_id=user.id,
            name=overrides.get("name", "test item"),
            category=overrides.get("category", "top"),
            color_primary=overrides.get("color_primary", "白"),
            color_secondary=overrides.get("color_secondary", None),
            seasons=overrides.get("seasons", ["spring", "summer"]),
            tags=overrides.get("tags", []),
            thickness=overrides.get("thickness", 1),
            status=overrides.get("status", "confirmed"),
            image_url=overrides.get("image_url", "/uploads/x.png"),
            image_hash=overrides.get("image_hash", "x" * 64),
            source=overrides.get("source", "manual"),
        )
        db.add(item)
        db.commit()
        db.refresh(item)
        return item

    return _make


# ---------- disabled flag ----------

class TestDisabled:
    def test_disabled_user_skips_check(self, db, make_user, patch_provider):
        patch_provider(30.0)
        user = make_user(
            weather_alert_enabled=False,
            last_temp_baseline=20.0,
        )
        alert = _maybe_create_alert(user, db)
        assert alert is None
        # No new alert row.
        assert db.scalars(select(WeatherAlert)).first() is None


# ---------- no location ----------

class TestNoLocation:
    def test_no_location_skips_check(self, db, make_user, patch_provider):
        patch_provider(30.0)
        user = make_user(
            last_known_lat=None,
            last_known_lon=None,
            last_temp_baseline=20.0,
        )
        alert = _maybe_create_alert(user, db)
        assert alert is None


# ---------- provider failure ----------

class TestProviderFailure:
    def test_provider_none_skips_silently(self, db, make_user, patch_provider):
        patch_provider(None)
        user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is None
        # Baseline not advanced.
        assert user.last_temp_baseline == 20.0


# ---------- first observation ----------

class TestFirstObservation:
    def test_no_baseline_writes_one_no_alert(self, db, make_user, patch_provider):
        patch_provider(20.0)
        user = make_user(last_temp_baseline=None)
        alert = _maybe_create_alert(user, db)
        assert alert is None
        db.refresh(user)
        assert user.last_temp_baseline == 20.0


# ---------- threshold ----------

class TestThreshold:
    def test_small_delta_no_alert(self, db, make_user, patch_provider):
        patch_provider(22.0)  # delta = +2
        user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is None
        # Baseline not advanced.
        db.refresh(user)
        assert user.last_temp_baseline == 20.0

    def test_cold_drop_creates_alert(self, db, make_user, patch_provider):
        patch_provider(10.0)  # delta = -10
        user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is not None
        assert alert.direction == "cold_drop"
        assert alert.temp_at_push == 20.0
        assert alert.temp_now == 10.0
        assert alert.delta == -10.0
        assert "冷" in alert.message
        assert "10°C" in alert.message
        # Baseline advanced to current temp.
        db.refresh(user)
        assert user.last_temp_baseline == 10.0

    def test_heat_spike_creates_alert(self, db, make_user, patch_provider):
        patch_provider(30.0)  # delta = +10
        user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is not None
        assert alert.direction == "heat_spike"
        assert alert.delta == 10.0
        assert "热" in alert.message
        assert "10°C" in alert.message

    def test_exact_threshold_creates_alert(self, db, make_user, patch_provider):
        # Spec: "降温 ≥ 8°C" — inclusive on 8.0 exactly.
        patch_provider(12.0)  # delta = -8.0
        user = make_make_user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is not None
        assert alert.direction == "cold_drop"

    def test_just_under_threshold_no_alert(self, db, make_user, patch_provider):
        patch_provider(12.1)  # delta = -7.9
        user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is None


# ---------- rate limit ----------

class TestRateLimit:
    def test_same_direction_today_does_not_recreate(self, db, make_user, patch_provider):
        # First call: create an alert.
        patch_provider(10.0)
        user = make_user(last_temp_baseline=20.0)
        first = _maybe_create_alert(user, db)
        assert first is not None

        # Second call, same direction, same day: even with a
        # further swing (which would normally cross the threshold),
        # no new alert.
        patch_provider(5.0)  # delta = 10 - 5 = +5 vs new baseline? No —
        # baseline is now 10.0 (advanced on first alert). 5.0 → delta
        # = -5, which is below threshold. Use a bigger swing to make
        # the point clearer.
        patch_provider(0.0)  # delta = -10 vs baseline 10
        second = _maybe_create_alert(user, db)
        assert second is None

        # Only the first alert exists.
        rows = db.scalars(select(WeatherAlert)).all()
        assert len(rows) == 1

    def test_other_direction_today_still_creates(self, db, make_user, patch_provider):
        # First: heat_spike alert.
        patch_provider(30.0)
        user = make_user(last_temp_baseline=20.0)
        first = _maybe_create_alert(user, db)
        assert first is not None
        assert first.direction == "heat_spike"

        # Same day, but now we drop (baseline is now 30, so going to
        # 20 = delta -10 → cold_drop). Different direction → allowed.
        # The weather cache is keyed by lat/lon and the first call
        # already populated it for (31.2, 121.5) — without clearing,
        # the second call would receive the cached 30.0 (not the
        # patched 20.0) and produce delta=0, no alert. The autouse
        # `_clear_cache` fixture only fires between tests, not between
        # the two calls within this test.
        weather_cache.clear()
        patch_provider(20.0)
        second = _maybe_create_alert(user, db)
        assert second is not None
        assert second.direction == "cold_drop"

        rows = db.scalars(select(WeatherAlert)).all()
        assert len(rows) == 2


# ---------- message length cap ----------

class TestMessage:
    @pytest.mark.parametrize("delta_now", [28.0, 30.0, -28.0, -30.0])
    def test_message_within_length_cap(self, db, make_user, patch_provider, delta_now):
        patch_provider(delta_now)
        user = make_user(last_temp_baseline=20.0)
        alert = _maybe_create_alert(user, db)
        assert alert is not None
        # Spec: ≤ 60 chars.
        assert len(alert.message) <= 60
        # And no health / medical advice keywords (per spec).
        for forbidden in ("医生", "病", "健康", "危险", "就医"):
            assert forbidden not in alert.message


# ---------- candidate attachment (10.3) ----------
#
# 10.3 attaches one candidate outfit to a freshly-created alert
# (best-effort — None when the wardrobe can't build one). The
# orchestrator uses the user's `last_known_lat/lon` + current temp
# to derive the band, then calls `run_recommendation` with k=1,
# occasion='休闲', season=today's calendar season.

class TestCandidateAttachment:
    def test_wardrobe_with_required_categories_attaches_candidate(
        self, db, make_user, make_item, patch_provider,
    ):
        patch_provider(30.0)  # delta = +10 → heat_spike
        user = make_user(last_temp_baseline=20.0)
        # Seed one of each required category, all spring-eligible
        # and thickness=1 (so a mild/band passes the filter).
        make_item(user, name="白T", category="top", thickness=1, seasons=["spring", "summer"])
        make_item(user, name="牛仔裤", category="bottom", thickness=2, seasons=["spring", "summer"])
        make_item(user, name="帆布鞋", category="shoe", thickness=2, seasons=["spring", "summer"])

        alert = _maybe_create_alert(user, db)
        assert alert is not None
        # Candidate was attached.
        assert alert.candidate_json is not None
        # Shape matches the orchestrator's RecommendCandidate (a list
        # of items + a score + a breakdown dict).
        assert "id" in alert.candidate_json
        assert "items" in alert.candidate_json
        assert isinstance(alert.candidate_json["items"], list)
        assert len(alert.candidate_json["items"]) >= 1
        assert "score" in alert.candidate_json
        assert "breakdown" in alert.candidate_json

    def test_wardrobe_missing_required_category_keeps_candidate_null(
        self, db, make_user, make_item, patch_provider,
    ):
        patch_provider(30.0)  # delta = +10 → heat_spike
        user = make_user(last_temp_baseline=20.0)
        # Only seed a top — no bottom, no shoe. Insufficient
        # wardrobe → no candidate, but the alert is still created.
        make_item(user, name="白T", category="top", thickness=1)

        alert = _maybe_create_alert(user, db)
        assert alert is not None
        assert alert.candidate_json is None

    def test_empty_wardrobe_keeps_candidate_null(
        self, db, make_user, patch_provider,
    ):
        patch_provider(30.0)
        user = make_user(last_temp_baseline=20.0)
        # No items at all.
        alert = _maybe_create_alert(user, db)
        assert alert is not None
        assert alert.candidate_json is None

    def test_no_alert_no_candidate_attached(
        self, db, make_user, make_item, patch_provider,
    ):
        # Below threshold → no alert, no candidate. The candidate
        # builder is only called on the alert-creation path.
        patch_provider(22.0)  # delta = +2, below threshold
        user = make_user(last_temp_baseline=20.0)
        make_item(user, name="白T", category="top", thickness=1)
        make_item(user, name="牛仔裤", category="bottom", thickness=2)
        make_item(user, name="帆布鞋", category="shoe", thickness=2)

        alert = _maybe_create_alert(user, db)
        assert alert is None
        # No row was inserted.
        assert db.scalars(select(WeatherAlert)).first() is None


# ---------- mark-read (10.4) ----------
#
# 10.4 adds `POST /me/inbox/{alert_id}/read`. The helper is
# idempotent (preserves the original `read_at`) and cross-tenant
# safe (returns None for alerts that don't belong to the caller).
# The unread_count math (alerts with read_at IS NULL) is exercised
# at the HTTP level by the E2E; here we just cover the row-level
# contract.

def _insert_alert(db, user, **overrides) -> WeatherAlert:
    """Insert a WeatherAlert row directly so the mark-read tests
    don't have to round-trip through `_maybe_create_alert` (which
    needs a full wardrobe + provider stub for the threshold check
    to fire)."""
    import uuid as uuid_mod
    row = WeatherAlert(
        id=overrides.get("id", str(uuid_mod.uuid4())),
        user_id=user.id,
        direction=overrides.get("direction", "cold_drop"),
        temp_at_push=overrides.get("temp_at_push", 20.0),
        temp_now=overrides.get("temp_now", 10.0),
        delta=overrides.get("delta", -10.0),
        message=overrides.get("message", "今天比上次冷 10°C,加件外套。"),
        candidate_json=overrides.get("candidate_json", None),
        read_at=overrides.get("read_at", None),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


class TestMarkRead:
    def test_unread_alert_gets_read_at(self, db, make_user):
        user = make_user()
        alert = _insert_alert(db, user, read_at=None)
        assert alert.read_at is None

        result = _mark_alert_read(user, alert.id, db)
        assert result is not None
        assert result.read_at is not None
        # Same row, written to DB.
        db.refresh(alert)
        assert alert.read_at == result.read_at

    def test_idempotent_preserves_original_read_at(self, db, make_user):
        user = make_user()
        first_read = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        alert = _insert_alert(db, user, read_at=first_read)

        # Call again — the original read_at must NOT be overwritten.
        # SQLite strips tzinfo on round-trip (it stores as ISO string
        # without offset), so compare the naive UTC value rather than
        # the tz-aware one we inserted.
        result = _mark_alert_read(user, alert.id, db)
        assert result is not None
        assert result.read_at == first_read.replace(tzinfo=None)

    def test_unknown_alert_returns_none(self, db, make_user):
        user = make_user()
        result = _mark_alert_read(user, "does-not-exist", db)
        assert result is None

    def test_other_users_alert_returns_none(self, db, make_user):
        # User A creates an alert; user B (a different user) tries
        # to mark it. Returns None — the HTTP layer maps that to
        # a 404 (we don't distinguish "doesn't exist" from
        # "exists but isn't yours").
        user_a = make_user(email="a@example.test")
        user_b = make_user(email="b@example.test")
        alert = _insert_alert(db, user_a)

        result = _mark_alert_read(user_b, alert.id, db)
        assert result is None
        # The alert was NOT modified.
        db.refresh(alert)
        assert alert.read_at is None
