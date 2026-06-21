"""Demo wardrobe for the prototype — a small, biased closet so the
recommendation has something interesting to choose between.

Delete or replace this when wiring the real wardrobe in.
"""
from typing import List
from datetime import date, timedelta

from .model import (
    Season, Category, Color, ClothingItem, WearRecord,
)


def demo_wardrobe() -> List[ClothingItem]:
    items: List[ClothingItem] = [
        # ---- Tops (上装) ----
        ClothingItem("T01", "白T",         Category.TOP, Color("白"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"休闲", "极简"}, thickness=1),
        ClothingItem("T02", "黑T",         Category.TOP, Color("黑"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER},
                     tags={"休闲", "极简", "街头"}, thickness=1),
        ClothingItem("T03", "白衬衫",       Category.TOP, Color("白"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"正式", "商务", "极简"}, thickness=2),
        ClothingItem("T04", "浅蓝衬衫",     Category.TOP, Color("浅蓝"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"正式", "商务"}, thickness=2),
        ClothingItem("T05", "条纹衫",       Category.TOP, Color("白", "深蓝"),
                     seasons={Season.SPRING, Season.AUTUMN},
                     tags={"休闲", "约会"}, thickness=2),
        ClothingItem("T06", "米色毛衣",     Category.TOP, Color("米"),
                     seasons={Season.AUTUMN, Season.WINTER},
                     tags={"休闲", "极简", "约会"}, thickness=3),
        ClothingItem("T07", "红针织衫",     Category.TOP, Color("红"),
                     seasons={Season.AUTUMN, Season.WINTER},
                     tags={"甜美", "约会"}, thickness=2),

        # ---- Bottoms (下装) ----
        ClothingItem("B01", "牛仔裤",       Category.BOTTOM, Color("深蓝"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER},
                     tags={"休闲", "街头"}, thickness=2),
        ClothingItem("B02", "黑西裤",       Category.BOTTOM, Color("黑"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER},
                     tags={"正式", "商务", "极简"}, thickness=2),
        ClothingItem("B03", "卡其裤",       Category.BOTTOM, Color("棕"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"休闲", "商务", "极简"}, thickness=2),
        ClothingItem("B04", "米色阔腿裤",   Category.BOTTOM, Color("米"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"休闲", "极简"}, thickness=2),
        ClothingItem("B05", "运动短裤",     Category.BOTTOM, Color("黑"),
                     seasons={Season.SUMMER},
                     tags={"运动", "街头"}, thickness=1),
        ClothingItem("B06", "加厚羊毛裤",   Category.BOTTOM, Color("深灰"),
                     seasons={Season.WINTER},
                     tags={"正式", "极简"}, thickness=3),

        # ---- Outers (外套) ----
        ClothingItem("O01", "黑色西装外套", Category.OUTER, Color("黑"),
                     seasons={Season.SPRING, Season.AUTUMN, Season.WINTER},
                     tags={"正式", "商务", "极简"}, thickness=2),
        ClothingItem("O02", "米色风衣",     Category.OUTER, Color("米"),
                     seasons={Season.SPRING, Season.AUTUMN},
                     tags={"正式", "极简", "约会"}, thickness=2),
        ClothingItem("O03", "灰色羊毛大衣", Category.OUTER, Color("灰"),
                     seasons={Season.AUTUMN, Season.WINTER},
                     tags={"正式", "极简"}, thickness=3),
        ClothingItem("O04", "牛仔外套",     Category.OUTER, Color("深蓝"),
                     seasons={Season.SPRING, Season.AUTUMN},
                     tags={"休闲", "街头"}, thickness=2),

        # ---- Shoes (鞋) ----
        ClothingItem("S01", "小白鞋",       Category.SHOE, Color("白"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"休闲", "极简"}, thickness=1),
        ClothingItem("S02", "黑皮鞋",       Category.SHOE, Color("黑"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER},
                     tags={"正式", "商务", "极简"}, thickness=2),
        ClothingItem("S03", "棕皮靴",       Category.SHOE, Color("棕"),
                     seasons={Season.AUTUMN, Season.WINTER},
                     tags={"正式", "街头"}, thickness=2),
        ClothingItem("S04", "运动鞋",       Category.SHOE, Color("白", "深蓝"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"运动", "休闲", "街头"}, thickness=1),
        ClothingItem("S05", "雪地靴",       Category.SHOE, Color("棕"),
                     seasons={Season.WINTER},
                     tags={"休闲", "街头"}, thickness=3),

        # ---- Bags (包) ----
        ClothingItem("BG01", "黑色公文包",   Category.BAG, Color("黑"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER},
                     tags={"正式", "商务", "极简"}),
        ClothingItem("BG02", "米色托特",     Category.BAG, Color("米"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"休闲", "极简"}),

        # ---- Accessories (配饰) ----
        ClothingItem("A01", "红丝巾",       Category.ACCESSORY, Color("红"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER},
                     tags={"约会", "甜美"}),
        ClothingItem("A02", "黑色棒球帽",   Category.ACCESSORY, Color("黑"),
                     seasons={Season.SPRING, Season.SUMMER, Season.AUTUMN},
                     tags={"休闲", "街头"}),
    ]
    return items


def demo_history() -> List[WearRecord]:
    """A few wear records so novelty scoring has bite.

    T06 (米色毛衣) was worn yesterday — should push down winter casual picks.
    B01 (牛仔裤) was worn 20 days ago — neutral.
    """
    today = date(2026, 6, 19)  # anchor for the prototype
    return [
        WearRecord(date=today - timedelta(days=1),  item_ids={"T06"}),
        WearRecord(date=today - timedelta(days=20), item_ids={"B01", "T01", "S01"}),
        WearRecord(date=today - timedelta(days=35), item_ids={"T03", "B02", "S02", "O01"}),
    ]
