"""Recommendation domain types — pure, lifted from
`prototype/recommendation/model.py`.

The values match the production enums in `app.models.enums` so the
orchestrator can map ORM rows directly into these dataclasses without
a value-translation layer.
"""
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Dict, List, Optional, Set


class Season(str, Enum):
    """Mirrors `app.models.enums.Season`. Explicit field on
    `RecommendContext` (ADR-0003): never inferred from `target_date`."""

    SPRING = "spring"  # 春
    SUMMER = "summer"  # 夏
    AUTUMN = "autumn"  # 秋
    WINTER = "winter"  # 冬


class Category(str, Enum):
    """Mirrors `app.models.enums.ClothingCategory`."""

    TOP = "top"          # 上装
    BOTTOM = "bottom"    # 下装
    OUTER = "outer"      # 外套
    SHOE = "shoe"        # 鞋
    BAG = "bag"          # 包
    ACCESSORY = "accessory"  # 配饰


# Required categories for a complete outfit. Bag & accessory are optional.
REQUIRED_CATEGORIES: List[Category] = [Category.TOP, Category.BOTTOM, Category.SHOE]
OPTIONAL_CATEGORIES: List[Category] = [Category.OUTER, Category.BAG, Category.ACCESSORY]


class Occasion(str, Enum):
    """Closed set for the recommendation scoring. The orchestrator maps
    the free-text `Outfit.occasion` value to one of these (with a
    CASUAL fallback for custom values)."""

    WORK = "work"      # 上班
    CASUAL = "casual"  # 休闲
    FORMAL = "formal"  # 正式
    SPORT = "sport"    # 运动
    DATE = "date"      # 约会


class WeatherBand(str, Enum):
    """Coarse weather band — a sibling of season (ADR-0003)."""

    HOT = "hot"          # 热
    WARM = "warm"        # 暖
    MILD = "mild"        # 适中
    COLD = "cold"        # 冷
    FREEZING = "freezing"  # 严寒


# Neutral colors — any combination of neutrals is safe.
NEUTRAL_COLORS: Set[str] = {"白", "黑", "灰", "米", "棕"}


@dataclass(frozen=True)
class Color:
    primary: str
    secondary: Optional[str] = None

    def has_neutral(self) -> bool:
        if self.primary in NEUTRAL_COLORS:
            return True
        if self.secondary and self.secondary in NEUTRAL_COLORS:
            return True
        return False


@dataclass(frozen=True)
class ClothingItem:
    id: str
    name: str
    category: Category
    color: Color
    seasons: Set[Season]
    tags: Set[str] = field(default_factory=set)
    # 1 = thin (T-shirt), 2 = medium (shirt/light sweater), 3 = thick (coat/wool)
    thickness: int = 2


@dataclass(frozen=True)
class WeatherContext:
    band: WeatherBand  # `temperature` is intentionally not stored — band is enough for filtering.


@dataclass(frozen=True)
class RecommendContext:
    weather: WeatherContext
    occasion: Occasion
    season: Season  # explicit, not inferred from target_date — see ADR-0003
    target_date: date


@dataclass
class CandidateOutfit:
    items: List[ClothingItem]
    score: float
    breakdown: Dict[str, float] = field(default_factory=dict)

    def item_ids(self) -> List[str]:
        return [i.id for i in self.items]


@dataclass(frozen=True)
class WearRecord:
    date: date
    item_ids: Set[str]
