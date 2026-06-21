"""Mock CV provider — deterministic, heuristic-based, controllable failure rate.

Replace with a real provider (e.g. Google Vision) by implementing
`CVProvider` and registering it in `get_default_provider`. The orchestrator
in `routers/clothing.py` only depends on the protocol.
"""
import hashlib
import os
import random
from typing import Optional

from ..config import get_settings
from ..models.enums import ClothingCategory, Season
from .base import CVFailure, CVProvider, CVResult


_FILENAME_CATEGORY_HINTS = {
    "shirt": ClothingCategory.TOP,
    "tee": ClothingCategory.TOP,
    "t-shirt": ClothingCategory.TOP,
    "blouse": ClothingCategory.TOP,
    "pant": ClothingCategory.BOTTOM,
    "trouser": ClothingCategory.BOTTOM,
    "jean": ClothingCategory.BOTTOM,
    "skirt": ClothingCategory.BOTTOM,
    "coat": ClothingCategory.OUTER,
    "jacket": ClothingCategory.OUTER,
    "blazer": ClothingCategory.OUTER,
    "shoe": ClothingCategory.SHOE,
    "sneaker": ClothingCategory.SHOE,
    "boot": ClothingCategory.SHOE,
    "heel": ClothingCategory.SHOE,
    "bag": ClothingCategory.BAG,
    "backpack": ClothingCategory.BAG,
    "purse": ClothingCategory.BAG,
    "hat": ClothingCategory.ACCESSORY,
    "cap": ClothingCategory.ACCESSORY,
    "scarf": ClothingCategory.ACCESSORY,
    "belt": ClothingCategory.ACCESSORY,
    "sock": ClothingCategory.ACCESSORY,
}

_BASICS = ["白", "黑", "灰", "米", "棕", "红", "橙", "黄", "绿", "蓝", "紫", "粉"]
_MODIFIERS = ["", "深", "浅", "亮", "暗"]


def _infer_category(filename: str) -> ClothingCategory:
    stem = os.path.splitext(os.path.basename(filename).lower())[0]
    for hint, cat in _FILENAME_CATEGORY_HINTS.items():
        if hint in stem:
            return cat
    return ClothingCategory.TOP


def _pick_color(seed: int, with_modifier: bool = True) -> str:
    basic = _BASICS[seed % len(_BASICS)]
    if not with_modifier:
        return basic
    mod = _MODIFIERS[(seed // len(_BASICS)) % len(_MODIFIERS)]
    return (mod or "") + basic


def _pick_seasons(seed: int) -> list[Season]:
    pool = list(Season)
    # Always at least one season; usually 2-3.
    n = 1 + (seed % 3)
    rng = random.Random(seed)
    rng.shuffle(pool)
    return sorted(pool[:n], key=lambda s: s.value)


class MockCVProvider:
    """Deterministic mock: same bytes → same result. Failure rate is read
    from settings each call (so tests can flip it via env).
    """

    def __init__(self, fail_rate: Optional[float] = None) -> None:
        self._fail_rate_override = fail_rate

    async def analyze(self, image_bytes: bytes, filename: str) -> CVResult:
        # Forced-failure switch (used by E2E test for the failure path).
        forced = os.environ.get("CV_FORCE_FAIL")
        if forced == "1":
            raise CVFailure("forced failure (test)")

        rate = self._fail_rate_override
        if rate is None:
            rate = float(os.environ.get("CV_FAIL_RATE", "0.0"))
        if rate > 0:
            digest = hashlib.sha256(image_bytes).digest()
            if (digest[0] / 255.0) < rate:
                raise CVFailure("simulated transient CV failure")

        digest = hashlib.sha256(image_bytes).digest()
        seed = int.from_bytes(digest[:4], "big")

        category = _infer_category(filename)
        primary = _pick_color(seed)
        secondary = _pick_color(seed + 1) if (seed & 0x1) else None
        seasons = _pick_seasons(seed >> 1)
        thickness = 1 + (seed % 3)

        return CVResult(
            category=category,
            color_primary=primary,
            color_secondary=secondary,
            seasons=seasons,
            thickness=thickness,
            confidence={
                "category": 0.9,
                "color_primary": 0.85,
                "color_secondary": 0.6 if secondary else 1.0,
                "seasons": 0.75,
                "thickness": 0.7,
            },
            raw={
                "provider": "mock",
                "filename": filename,
                "bytes_len": len(image_bytes),
                "seed": seed,
            },
        )


def get_default_provider() -> CVProvider:
    return MockCVProvider()
