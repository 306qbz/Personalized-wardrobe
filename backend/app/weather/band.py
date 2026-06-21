"""Temperature → WeatherBand mapping (issue 09).

The boundaries are deliberately simple and stable — the recommender
treats them as a coarse filter, not a precise decision. A user in
"boundary weather" (e.g. 19.5°C) gets MILD; a 0.1°C drop flips to
COLD. That's the right granularity for picking a coat or a T-shirt,
and matches the prototype's `band_for_temperature` table.

The function is pure: takes a Celsius float, returns a `WeatherBand`
enum value. The orchestrator calls it once per request (with the
provider's value, or with a sentinel for "no data" — see
`get_current_temperature` for the None path).
"""
from ..recommendation import WeatherBand


# Boundaries (°C, inclusive lower bound of each band).
# Anything >= 28 is HOT, >= 20 is WARM, >= 10 is MILD, >= 0 is COLD,
# below 0 is FREEZING.
_BAND_BOUNDARIES: tuple[tuple[float, WeatherBand], ...] = (
    (28.0, WeatherBand.HOT),
    (20.0, WeatherBand.WARM),
    (10.0, WeatherBand.MILD),
    (0.0, WeatherBand.COLD),
)


def band_for_temperature(celsius: float) -> WeatherBand:
    """Map a Celsius temperature to a coarse `WeatherBand`.

    Examples:
        band_for_temperature(30)   == WeatherBand.HOT
        band_for_temperature(20)   == WeatherBand.WARM  (lower bound)
        band_for_temperature(19.9) == WeatherBand.MILD
        band_for_temperature(-5)   == WeatherBand.FREEZING
    """
    for lo, band in _BAND_BOUNDARIES:
        if celsius >= lo:
            return band
    return WeatherBand.FREEZING
