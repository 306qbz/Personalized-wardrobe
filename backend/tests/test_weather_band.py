"""Unit tests for the band_for_temperature mapping (issue 09).

The boundaries are part of the spec (28 / 20 / 10 / 0 °C). If a
future issue decides to shift a boundary, this test fails and
forces the change to be deliberate — the boundary shows up in
lots of places (orchestrator fallback, response, cache key
adjacency) so silent shifts would surprise users.
"""
import pytest

from app.recommendation import WeatherBand
from app.weather import band_for_temperature


class TestBandForTemperature:
    @pytest.mark.parametrize(
        "celsius,expected",
        [
            (40.0, WeatherBand.HOT),
            (30.0, WeatherBand.HOT),
            (28.0, WeatherBand.HOT),       # boundary (inclusive)
            (27.9, WeatherBand.WARM),
            (25.0, WeatherBand.WARM),
            (20.0, WeatherBand.WARM),      # boundary (inclusive)
            (19.9, WeatherBand.MILD),
            (15.0, WeatherBand.MILD),
            (10.0, WeatherBand.MILD),      # boundary (inclusive)
            (9.9, WeatherBand.COLD),
            (5.0, WeatherBand.COLD),
            (0.0, WeatherBand.COLD),       # boundary (inclusive)
            (-0.1, WeatherBand.FREEZING),
            (-10.0, WeatherBand.FREEZING),
            (-40.0, WeatherBand.FREEZING),
        ],
    )
    def test_boundaries(self, celsius, expected):
        assert band_for_temperature(celsius) == expected

    def test_zero_is_cold_not_freezing(self):
        # 0°C is the WINTER / COLD boundary — water freezes below it,
        # but at exactly 0 a thick coat is "fine" rather than
        # required. The prototype's mapping agrees.
        assert band_for_temperature(0.0) == WeatherBand.COLD

    def test_just_below_zero_is_freezing(self):
        assert band_for_temperature(-0.1) == WeatherBand.FREEZING
