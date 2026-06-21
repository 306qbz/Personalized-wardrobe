"""Data model for the recommendation prototype.

These types mirror the project's domain glossary in CONTEXT.md.
The naming and structure are deliberately close to the eventual
real module so the validated logic can be lifted out later.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Set, Dict
from datetime import date


class Season(Enum):
    SPRING = "春"
    SUMMER = "夏"
    AUTUMN = "秋"
    WINTER = "冬"


class Category(Enum):
    TOP = "上装"
    BOTTOM = "下装"
    OUTER = "外套"
    SHOE = "鞋"
    BAG = "包"
    ACCESSORY = "配饰"


# Required categories for a complete outfit. Bag & accessory are optional.
REQUIRED_CATEGORIES: List[Category] = [Category.TOP, Category.BOTTOM, Category.SHOE]
OPTIONAL_CATEGORIES: List[Category] = [Category.OUTER, Category.BAG, Category.ACCESSORY]


class Occasion(Enum):
    WORK = "上班"
    CASUAL = "休闲"
    FORMAL = "正式"
    SPORT = "运动"
    DATE = "约会"


class WeatherBand(Enum):
    """Coarse weather band derived from temperature."""
    HOT = "热"
    WARM = "暖"
    MILD = "适中"
    COLD = "冷"
    FREEZING = "严寒"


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
    temperature: int  # celsius
    band: WeatherBand


@dataclass(frozen=True)
class RecommendContext:
    weather: WeatherContext
    occasion: Occasion
    season: Season  # explicit, not inferred from target_date — see ADR to follow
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
