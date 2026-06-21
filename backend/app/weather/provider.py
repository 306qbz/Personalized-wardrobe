"""Weather provider abstraction (issue 09).

A `WeatherProvider` exposes a single method:
    get_current_temperature(lat, lon) -> Optional[float]

Returning `None` means "could not determine the temperature right
now" — the orchestrator's contract treats that the same as a
network failure: fall back to the user's manual `weather_band`.

The factory at the bottom of this module reads `WEATHER_PROVIDER`
once at import time and instantiates the matching provider. We
deliberately don't read the env per request — picking a provider
mid-request would mean racing with the orchestrator's threads, and
the test fixture sets the env before app boot anyway.

For local dev, set `WEATHER_PROVIDER=mock` and optionally
`WEATHER_MOCK_TEMP=12.3` to control the response. The default is
the real Open-Meteo client (no API key needed for non-commercial
use, returns current temperature in Celsius).
"""
import os
from typing import Optional, Protocol


class WeatherProvider(Protocol):
    """The contract every weather backend implements."""

    def get_current_temperature(
        self, lat: float, lon: float
    ) -> Optional[float]:
        """Return the current temperature in °C, or None on any
        failure (network, timeout, malformed response, missing field).
        Implementations MUST NOT raise — they return None."""
        ...


def _rounded_key(lat: float, lon: float) -> tuple[float, float]:
    """Quantise to ~0.1° (~11 km) so two GPS readings from the same
    user in the same neighbourhood hit the same cache slot."""
    return (round(lat, 1), round(lon, 1))


def get_current_temperature(
    provider: WeatherProvider, lat: float, lon: float
) -> Optional[float]:
    """Provider-agnostic call with a TTL cache in front.

    The cache is checked first; on miss, the provider is called and
    the result is stored (even if it's None — a known-failure
    shouldn't re-hit the upstream for the next 15 min). Subsequent
    calls within the TTL return the cached value without hitting
    the network.
    """
    from .cache import weather_cache

    key = _rounded_key(lat, lon)
    cached, hit = weather_cache.get(key)
    if hit:
        return cached

    value = provider.get_current_temperature(lat, lon)
    weather_cache.set(key, value)
    return value


# ---------- Open-Meteo (default) ----------

class OpenMeteoProvider:
    """Real provider: hits Open-Meteo's free `current_weather` endpoint.

    No API key needed for non-commercial use. 3s timeout on both
    connect and read — we want to fail fast, not block the
    orchestrator waiting for a slow upstream.
    """

    ENDPOINT = "https://api.open-meteo.com/v1/forecast"

    def __init__(self, timeout_seconds: float = 3.0) -> None:
        self._timeout = timeout_seconds

    def get_current_temperature(
        self, lat: float, lon: float
    ) -> Optional[float]:
        try:
            import httpx  # local import — keeps test env lighter

            res = httpx.get(
                self.ENDPOINT,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m",
                    "wind_speed_unit": "kmh",
                    "temperature_unit": "celsius",
                },
                timeout=self._timeout,
            )
            if res.status_code != 200:
                return None
            payload = res.json()
            current = payload.get("current") or {}
            temp = current.get("temperature_2m")
            if isinstance(temp, (int, float)):
                return float(temp)
            return None
        except Exception:
            # Network error, timeout, JSON parse error, schema drift —
            # all surface as None. The orchestrator's fallback path
            # will use the user's manual band.
            return None


# ---------- Mock (env-driven, used in tests + local dev) ----------

class MockWeatherProvider:
    """Returns a deterministic temperature controlled by `WEATHER_MOCK_TEMP`
    (a float, °C). If the env var is unset, returns 15.0. Returning
    None is supported by setting `WEATHER_MOCK_TEMP=none` — used by
    the orchestrator-failure test."""

    def __init__(self, value: Optional[float]) -> None:
        self._value = value

    def get_current_temperature(
        self, lat: float, lon: float
    ) -> Optional[float]:
        return self._value


# ---------- factory ----------

_built: Optional[WeatherProvider] = None


def _build_provider() -> WeatherProvider:
    name = os.environ.get("WEATHER_PROVIDER", "open_meteo").strip().lower()
    if name == "mock":
        raw = os.environ.get("WEATHER_MOCK_TEMP", "15.0").strip()
        if raw.lower() == "none":
            return MockWeatherProvider(None)
        try:
            return MockWeatherProvider(float(raw))
        except ValueError:
            # Garbage in env — default to a middling temperature
            # rather than 500ing on app boot.
            return MockWeatherProvider(15.0)
    return OpenMeteoProvider()


def weather_provider() -> WeatherProvider:
    """Return the process-wide provider. Built once at first call."""
    global _built
    if _built is None:
        _built = _build_provider()
    return _built


def reset_weather_provider_for_tests() -> None:
    """Test seam: drop the cached provider so the next call re-reads
    the env. The orchestrator unit tests use this to swap the
    provider mid-process."""
    global _built
    _built = None
