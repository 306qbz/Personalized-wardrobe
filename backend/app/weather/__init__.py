"""Weather module (issue 09): provider abstraction, temperature→band
mapping, and a small TTL cache.

The orchestrator only ever calls `get_current_temperature(lat, lon)`
through the module-level `weather_provider` factory. Tests inject a
mock by setting `WEATHER_PROVIDER=mock` in the environment before
the app boots — the factory reads the env at import time, not per
request, so flipping providers in tests is a one-line fixture.
"""
from .band import band_for_temperature
from .cache import TTLCache, weather_cache
from .provider import (
    MockWeatherProvider,
    OpenMeteoProvider,
    WeatherProvider,
    get_current_temperature,
    weather_provider,
)

__all__ = [
    "band_for_temperature",
    "TTLCache",
    "weather_cache",
    "WeatherProvider",
    "OpenMeteoProvider",
    "MockWeatherProvider",
    "get_current_temperature",
    "weather_provider",
]
