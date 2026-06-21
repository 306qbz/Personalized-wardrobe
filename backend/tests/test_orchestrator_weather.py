"""Unit tests for the orchestrator's weather-band resolution (issue 09).

We test the helper `_resolve_weather_band` directly rather than
through a full HTTP request — the helper is where the "auto vs
manual" precedence lives, and it's pure (no DB). For the actual
recommendation behaviour with a real band (FREEZING excludes thin
T-shirts, etc.) see `test_recommendation.py::TestRecommend`.

The weather provider is swapped at module level via
`reset_weather_provider_for_tests` and `monkeypatch.setattr` on
`app.routers.recommendation.weather_provider`. The cache is cleared
between tests so a cached value from a previous test doesn't leak.
"""
import pytest
from fastapi import HTTPException

from app.recommendation import WeatherBand
from app.routers.recommendation import _resolve_weather_band
from app.schemas.recommendation import Location, RecommendationRequest
from app.weather.cache import weather_cache


# ---------- helpers ----------

class _StaticProvider:
    """A provider that returns a fixed value (or None) regardless
    of input. Used in place of the Open-Meteo client so the
    tests don't hit the network."""

    def __init__(self, value):
        self._value = value
        self.calls = 0

    def get_current_temperature(self, lat, lon):
        self.calls += 1
        return self._value


@pytest.fixture(autouse=True)
def _clear_cache():
    weather_cache.clear()
    yield
    weather_cache.clear()


@pytest.fixture
def payload_factory():
    """Build a RecommendationRequest with sensible defaults — the
    `weather_band` and `location` fields are the only ones we vary."""

    def _make(**overrides):
        base = dict(
            occasion="休闲",
            weather_band="mild",
            target_date=None,
            season=None,
            k=5,
            location=None,
        )
        base.update(overrides)
        return RecommendationRequest(**base)

    return _make


@pytest.fixture
def patch_provider(monkeypatch):
    """Return a function that swaps `weather_provider` for a
    `_StaticProvider` with a given value."""

    def _patch(value):
        from app.routers import recommendation as router_mod

        provider = _StaticProvider(value)
        monkeypatch.setattr(router_mod, "weather_provider", lambda: provider)
        return provider

    return _patch


# ---------- auto path ----------

class TestAutoPath:
    def test_location_with_temperature_returns_auto_band(self, payload_factory, patch_provider):
        # 30°C → HOT.
        patch_provider(30.0)
        req = payload_factory(location=Location(lat=31.2, lon=121.5), weather_band="mild")
        band, source = _resolve_weather_band(req)
        assert band == WeatherBand.HOT
        assert source == "auto"

    def test_location_with_freezing_temperature(self, payload_factory, patch_provider):
        patch_provider(-10.0)
        req = payload_factory(location=Location(lat=31.2, lon=121.5))
        band, source = _resolve_weather_band(req)
        assert band == WeatherBand.FREEZING
        assert source == "auto"

    def test_auto_band_overrides_manual_band(self, payload_factory, patch_provider):
        # The user picked "mild" but the provider says -5°C → FREEZING.
        # Auto wins.
        patch_provider(-5.0)
        req = payload_factory(
            location=Location(lat=31.2, lon=121.5),
            weather_band="mild",
        )
        band, source = _resolve_weather_band(req)
        assert band == WeatherBand.FREEZING
        assert source == "auto"

    def test_provider_called_only_once_per_key(self, payload_factory, patch_provider):
        # Caching — the second resolve should not re-call the provider.
        provider = patch_provider(20.0)
        req = payload_factory(location=Location(lat=31.2, lon=121.5))
        _resolve_weather_band(req)
        _resolve_weather_band(req)
        _resolve_weather_band(req)
        assert provider.calls == 1

    def test_provider_called_again_for_different_keys(self, payload_factory, patch_provider):
        provider = patch_provider(20.0)
        req1 = payload_factory(location=Location(lat=31.2, lon=121.5))
        req2 = payload_factory(location=Location(lat=39.9, lon=116.4))  # Beijing
        _resolve_weather_band(req1)
        _resolve_weather_band(req2)
        assert provider.calls == 2


# ---------- fallback path ----------

class TestFallback:
    def test_provider_failure_falls_back_to_manual(self, payload_factory, patch_provider):
        # Provider returns None (e.g. network error, timeout).
        patch_provider(None)
        req = payload_factory(
            location=Location(lat=31.2, lon=121.5),
            weather_band="cold",
        )
        band, source = _resolve_weather_band(req)
        assert band == WeatherBand.COLD
        assert source == "manual"

    def test_no_location_uses_manual_band(self, payload_factory, patch_provider):
        # The provider should NOT be called at all.
        provider = patch_provider(30.0)
        req = payload_factory(weather_band="warm")
        band, source = _resolve_weather_band(req)
        assert band == WeatherBand.WARM
        assert source == "manual"
        assert provider.calls == 0

    def test_provider_failure_with_no_manual_raises_400(self, payload_factory, patch_provider):
        patch_provider(None)
        req = payload_factory(
            location=Location(lat=31.2, lon=121.5),
            weather_band=None,
        )
        with pytest.raises(HTTPException) as exc:
            _resolve_weather_band(req)
        assert exc.value.status_code == 400
        assert "weather source required" in exc.value.detail

    def test_no_location_no_manual_raises_400(self, payload_factory, patch_provider):
        req = payload_factory(weather_band=None, location=None)
        with pytest.raises(HTTPException) as exc:
            _resolve_weather_band(req)
        assert exc.value.status_code == 400


# ---------- band validation ----------

class TestBandValidation:
    def test_unknown_manual_band_raises_400(self, payload_factory, patch_provider):
        patch_provider(None)
        req = payload_factory(location=None, weather_band="TOO_HOT")
        with pytest.raises(HTTPException) as exc:
            _resolve_weather_band(req)
        assert exc.value.status_code == 400
        assert "unknown weather_band" in exc.value.detail
