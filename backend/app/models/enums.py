"""Domain enums (aligned with CONTEXT.md glossary)."""
from enum import Enum


class ClothingCategory(str, Enum):
    """Top-level categories — 6 entries, no hierarchy. See CONTEXT.md."""

    TOP = "top"          # 上装
    BOTTOM = "bottom"    # 下装
    OUTER = "outer"      # 外套
    SHOE = "shoe"        # 鞋
    BAG = "bag"          # 包
    ACCESSORY = "accessory"  # 配饰


class Season(str, Enum):
    SPRING = "spring"  # 春
    SUMMER = "summer"  # 夏
    AUTUMN = "autumn"  # 秋
    WINTER = "winter"  # 冬


class ClothingStatus(str, Enum):
    """`pending` until the user confirms CV-detected fields; `confirmed`
    for manual entry (issue 02) and after user review (issue 03)."""

    PENDING = "pending"
    CONFIRMED = "confirmed"


class ClothingSource(str, Enum):
    """Provenance of the item. Used to route behaviour later (e.g. issue 12
    needs to mark copied items so original-author changes don't propagate)."""

    MANUAL = "manual"  # manually entered (issue 02)
    CV = "cv"          # entered via photo + CV pipeline (issue 03)
    COPIED = "copied"  # copied from a public Outfit (issue 13)


# The 5 fixed Occasion values from CONTEXT.md (issue 05). Custom user
# values are also allowed (stored as free-text). The frontend surfaces
# these as suggested chips plus a free-text entry; the "我的场合" list is
# derived from the user's existing Outfits.
FIXED_OCCASIONS: tuple[str, ...] = ("上班", "休闲", "正式", "运动", "约会")
