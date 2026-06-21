"""Seed a new account with rich content (student, gender-neutral, 30 items + 10 outfits + 20 wear records).

Writes go through the FastAPI HTTP API exactly as the frontend would, so the
data has the same shape (image_hash dedupe, CV skipped via manual path, etc.).
Soft-deletes use SQLAlchemy directly because the API doesn't expose them.
"""
from __future__ import annotations

import base64
import json
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
import zlib
from http.cookiejar import CookieJar
from typing import Any

API = "http://127.0.0.1:8000"


def make_png(rgb: tuple[int, int, int]) -> bytes:
    """Build a minimal valid 1x1 RGB PNG of the given colour."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)  # 8-bit RGB
    # filter byte 0 (None) + 3 bytes pixel
    raw = b"\x00" + bytes(rgb)
    idat = zlib.compress(raw, 9)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


# Generate 30 distinct colours so each item gets a unique image_hash
# (per-user dedupe on the wardrobe backend would reject duplicates).
def _gen_colours(n: int) -> list[tuple[int, int, int]]:
    seen: set[tuple[int, int, int]] = set()
    out: list[tuple[int, int, int]] = []
    # Mix of light/dark hues with varied R/G/B ratios
    palette = [
        (245, 245, 240), (28, 28, 30),   (220, 200, 170), (235, 200, 60),
        (235, 240, 245), (90, 130, 175), (245, 245, 245), (110, 120, 80),
        (130, 130, 130), (40, 40, 45),   (200, 180, 150), (50, 70, 110),
        (160, 185, 215), (30, 30, 30),   (20, 25, 30),    (45, 50, 40),
        (200, 180, 140), (35, 35, 40),   (90, 90, 95),    (25, 25, 30),
        (170, 170, 175), (250, 250, 250),(110, 110, 115), (90, 65, 45),
        (175, 195, 215), (95, 100, 70),  (60, 80, 100),   (140, 90, 60),
        (200, 100, 90),  (100, 150, 100),
    ]
    for c in palette:
        if c not in seen:
            seen.add(c)
            out.append(c)
            if len(out) == n:
                return out
    # fallback: jitter
    i = 0
    while len(out) < n:
        c = ((i * 47) % 256, (i * 89) % 256, (i * 113) % 256)
        if c not in seen:
            seen.add(c)
            out.append(c)
        i += 1
    return out

_COLOURS = _gen_colours(30)

# ---------- http helpers ----------
class Client:
    def __init__(self) -> None:
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.csrf: str | None = None

    def _request(self, method: str, path: str, *, json_body: dict | None = None,
                 multipart: dict | None = None) -> dict | list:
        url = API + path
        headers: dict[str, str] = {}
        data: bytes | None = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif multipart is not None:
            boundary = "----seedboundary123"
            lines: list[bytes] = []
            for k, v in multipart.items():
                if isinstance(v, tuple):
                    fname, fbytes, ctype = v
                    lines.append(f"--{boundary}\r\n".encode())
                    lines.append(
                        f'Content-Disposition: form-data; name="{k}"; filename="{fname}"\r\n'.encode()
                    )
                    lines.append(f"Content-Type: {ctype}\r\n\r\n".encode())
                    lines.append(fbytes)
                    lines.append(b"\r\n")
                else:
                    lines.append(f"--{boundary}\r\n".encode())
                    lines.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
                    lines.append(str(v).encode("utf-8"))
                    lines.append(b"\r\n")
            lines.append(f"--{boundary}--\r\n".encode())
            data = b"".join(lines)
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        if method != "GET" and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            raise RuntimeError(f"{method} {path} -> {e.code}: {body[:300].decode('utf-8', 'replace')}")
        if not body:
            return {}
        return json.loads(body)

    def get(self, path: str) -> Any:
        return self._request("GET", path)

    def post(self, path: str, json_body: dict | None = None, *, multipart: dict | None = None) -> Any:
        return self._request("POST", path, json_body=json_body, multipart=multipart)

    def patch(self, path: str, json_body: dict) -> Any:
        return self._request("PATCH", path, json_body=json_body)

    def delete(self, path: str) -> Any:
        return self._request("DELETE", path)

    def refresh_csrf(self) -> None:
        r = self.get("/auth/csrf")
        self.csrf = r["message"]


# ---------- content ----------
EMAIL = "student@example.com"
PASSWORD = "Student2026!"

# 30 items: 11 top, 9 bottom, 6 shoe, 4 outer
ITEMS: list[dict] = [
    # tops (11)
    {"name": "白色基础圆领T恤",     "category": "top",    "color_primary": "white",  "color_secondary": "",   "seasons": "summer",              "tags": "基础,日常,短袖",     "thickness": 1},
    {"name": "黑色印花T恤",         "category": "top",    "color_primary": "black",  "color_secondary": "",   "seasons": "summer",              "tags": "印花,街头",           "thickness": 1},
    {"name": "杏色V领T恤",          "category": "top",    "color_primary": "beige",  "color_secondary": "",   "seasons": "summer",              "tags": "V领,基础",             "thickness": 1},
    {"name": "黄色短袖T恤",         "category": "top",    "color_primary": "yellow", "color_secondary": "",   "seasons": "summer",              "tags": "亮色,休闲",           "thickness": 1},
    {"name": "白底蓝条纹短袖衬衫",  "category": "top",    "color_primary": "white",  "color_secondary": "blue","seasons": "summer",              "tags": "条纹,通勤",           "thickness": 1},
    {"name": "浅蓝牛津纺衬衫",      "category": "top",    "color_primary": "blue",   "color_secondary": "",   "seasons": "spring,summer",       "tags": "通勤,正式",           "thickness": 1},
    {"name": "白色小翻领Polo",      "category": "top",    "color_primary": "white",  "color_secondary": "",   "seasons": "summer",              "tags": "Polo,运动休闲",       "thickness": 1},
    {"name": "军绿工装短袖衬衫",    "category": "top",    "color_primary": "olive",  "color_secondary": "",   "seasons": "spring,summer",       "tags": "工装,复古",           "thickness": 1},
    {"name": "灰色圆领卫衣",        "category": "top",    "category_disp": "卫衣(当作top)", "color_primary": "gray",   "color_secondary": "",   "seasons": "spring,autumn",       "tags": "卫衣,基础",           "thickness": 2},
    {"name": "黑色连帽卫衣",        "category": "top",    "color_primary": "black",  "color_secondary": "",   "seasons": "autumn,winter",       "tags": "连帽,街头",           "thickness": 3},
    {"name": "杏色圆领针织衫",      "category": "top",    "color_primary": "beige",  "color_secondary": "",   "seasons": "spring,autumn",       "tags": "针织,温柔",           "thickness": 2},
    # bottoms (9)
    {"name": "深蓝直筒牛仔裤",      "category": "bottom", "color_primary": "blue",   "color_secondary": "",   "seasons": "spring,summer,autumn","tags": "牛仔,百搭",           "thickness": 2},
    {"name": "浅蓝九分牛仔裤",      "category": "bottom", "color_primary": "blue",   "color_secondary": "",   "seasons": "summer",              "tags": "牛仔,九分",           "thickness": 2},
    {"name": "黑色直筒休闲裤",      "category": "bottom", "color_primary": "black",  "color_secondary": "",   "seasons": "spring,summer,autumn","tags": "直筒,通勤",           "thickness": 2},
    {"name": "黑色工装长裤",        "category": "bottom", "color_primary": "black",  "color_secondary": "",   "seasons": "spring,autumn",       "tags": "工装,口袋",           "thickness": 2},
    {"name": "卡其色宽松短裤",      "category": "bottom", "color_primary": "khaki",  "color_secondary": "",   "seasons": "summer",              "tags": "短裤,休闲",           "thickness": 1},
    {"name": "黑色运动短裤",        "category": "bottom", "color_primary": "black",  "color_secondary": "",   "seasons": "summer",              "tags": "运动,速干",           "thickness": 1},
    {"name": "深灰束脚卫裤",        "category": "bottom", "color_primary": "gray",   "color_secondary": "",   "seasons": "autumn,winter",       "tags": "束脚,居家",           "thickness": 3},
    {"name": "黑色九分西装裤",      "category": "bottom", "color_primary": "black",  "color_secondary": "",   "seasons": "spring,summer,autumn","tags": "西装,通勤",           "thickness": 2},
    {"name": "格纹宽松短裤",        "category": "bottom", "color_primary": "gray",   "color_secondary": "white","seasons": "summer",             "tags": "格纹,度假",           "thickness": 1},
    # shoes (6)
    {"name": "白色低帮帆布鞋",      "category": "shoe",   "color_primary": "white",  "color_secondary": "",   "seasons": "spring,summer,autumn","tags": "帆布,百搭",           "thickness": 1},
    {"name": "黑白经典板鞋",        "category": "shoe",   "color_primary": "white",  "color_secondary": "black","seasons": "spring,summer,autumn","tags": "板鞋,经典",          "thickness": 1},
    {"name": "黑色透气运动鞋",      "category": "shoe",   "color_primary": "black",  "color_secondary": "",   "seasons": "spring,summer,autumn","tags": "运动,透气",           "thickness": 1},
    {"name": "灰色缓震跑鞋",        "category": "shoe",   "color_primary": "gray",   "color_secondary": "",   "seasons": "spring,summer,autumn","tags": "跑步,缓震",           "thickness": 1},
    {"name": "棕色马丁靴",          "category": "shoe",   "color_primary": "brown",  "color_secondary": "",   "seasons": "autumn,winter",       "tags": "靴子,工装",           "thickness": 2},
    {"name": "黑色凉鞋",            "category": "shoe",   "color_primary": "black",  "color_secondary": "",   "seasons": "summer",              "tags": "凉鞋,度假",           "thickness": 1},
    # outers (4)
    {"name": "黑色薄款教练夹克",    "category": "outer",  "color_primary": "black",  "color_secondary": "",   "seasons": "spring,autumn",       "tags": "夹克,运动",           "thickness": 1},
    {"name": "浅蓝水洗牛仔外套",    "category": "outer",  "color_primary": "blue",   "color_secondary": "",   "seasons": "spring,autumn",       "tags": "牛仔,复古",           "thickness": 2},
    {"name": "军绿薄棉立领外套",    "category": "outer",  "color_primary": "olive",  "color_secondary": "",   "seasons": "autumn,winter",       "tags": "棉服,立领",           "thickness": 3},
    {"name": "灰色拉链卫衣外套",    "category": "outer",  "color_primary": "gray",   "color_secondary": "",   "seasons": "spring,autumn",       "tags": "拉链,卫衣外套",       "thickness": 2},
]
assert len(ITEMS) == 30, f"need 30, got {len(ITEMS)}"


def by_name(items: list[dict], *names: str) -> list[dict]:
    """Pick the created-item dicts whose `name` matches, in given order."""
    by = {it["name"]: it for it in items}
    out = [by[n] for n in names]
    assert all(out), f"missing: {names}"
    return out


# 10 outfits: (name, item_names, occasion, seasons)
OUTFITS: list[dict] = [
    {"name": "日常上课 A",          "items": ["白色基础圆领T恤", "深蓝直筒牛仔裤", "白色低帮帆布鞋", "浅蓝水洗牛仔外套"], "occasion": "上课",   "seasons": ["summer"]},
    {"name": "日常上课 B",          "items": ["黑色印花T恤", "黑色直筒休闲裤", "黑色透气运动鞋"],                                  "occasion": "上课",   "seasons": ["summer"]},
    {"name": "夏夜散步",            "items": ["黄色短袖T恤", "卡其色宽松短裤", "白色低帮帆布鞋"],                                  "occasion": "休闲",   "seasons": ["summer"]},
    {"name": "操场跑步",            "items": ["黑色连帽卫衣", "黑色运动短裤", "灰色缓震跑鞋"],                                    "occasion": "运动",   "seasons": ["summer", "autumn"]},
    {"name": "通勤面试",            "items": ["白底蓝条纹短袖衬衫", "黑色九分西装裤", "黑白经典板鞋"],                              "occasion": "通勤",   "seasons": ["summer"]},
    {"name": "周末逛街",            "items": ["白底蓝条纹短袖衬衫", "浅蓝九分牛仔裤", "白色低帮帆布鞋"],                            "occasion": "出门",   "seasons": ["summer"]},
    {"name": "居家懒散",            "items": ["灰色圆领卫衣", "深灰束脚卫裤", "黑色透气运动鞋"],                                  "occasion": "居家",   "seasons": ["spring", "autumn"]},
    {"name": "微凉晚风",            "items": ["杏色V领T恤", "黑色工装长裤", "黑白经典板鞋", "黑色薄款教练夹克"],                     "occasion": "出门",   "seasons": ["spring", "autumn"]},
    {"name": "初秋周末",            "items": ["杏色圆领针织衫", "黑色直筒休闲裤", "棕色马丁靴", "灰色拉链卫衣外套"],                  "occasion": "出门",   "seasons": ["autumn"]},
    {"name": "深秋上课",            "items": ["军绿工装短袖衬衫", "深蓝直筒牛仔裤", "黑色透气运动鞋", "军绿薄棉立领外套"],             "occasion": "上课",   "seasons": ["autumn"]},
]
assert len(OUTFITS) == 10


# 20 wear records: list of (outfit_name, date). Most recent: 6/18, 6/19, 6/20.
# Spread the remaining 17 across 5/30 — 6/17.
WEAR_RECORDS: list[tuple[str, str]] = [
    # the past 3 days (focus)
    ("日常上课 A",   "2026-06-18"),
    ("周末逛街",     "2026-06-19"),
    ("日常上课 B",   "2026-06-20"),
    # the prior stretch
    ("夏夜散步",     "2026-06-17"),
    ("通勤面试",     "2026-06-15"),
    ("日常上课 A",   "2026-06-14"),
    ("居家懒散",     "2026-06-13"),
    ("操场跑步",     "2026-06-11"),
    ("微凉晚风",     "2026-06-09"),
    ("初秋周末",     "2026-06-07"),
    ("日常上课 B",   "2026-06-06"),
    ("夏夜散步",     "2026-06-05"),
    ("通勤面试",     "2026-06-03"),
    ("日常上课 A",   "2026-06-02"),
    ("操场跑步",     "2026-05-31"),
    ("深秋上课",     "2026-05-30"),
    ("日常上课 B",   "2026-05-29"),
    ("微凉晚风",     "2026-05-27"),
    ("初秋周末",     "2026-05-24"),
    ("日常上课 A",   "2026-05-22"),
]
assert len(WEAR_RECORDS) == 20


def main() -> int:
    c = Client()
    print("== register/login ==")
    try:
        c.post("/auth/register", {"email": EMAIL, "password": PASSWORD})
        is_new = True
    except RuntimeError as e:
        if "400" in str(e):
            c.post("/auth/login", {"email": EMAIL, "password": PASSWORD})
            is_new = False
        else:
            raise
    c.refresh_csrf()
    me = c.get("/auth/me")
    print(f"  user id = {me['id']}, email = {me['email']}  (new={is_new})")

    # Wipe any prior seed data so the script is idempotent.
    print("== wipe prior data for this user ==")
    import os
    os.environ.setdefault("DATABASE_URL", "sqlite:///./wardrobe.db")
    sys.path.insert(0, ".")
    from app.database import SessionLocal  # type: ignore
    from app.models.user import User  # type: ignore
    from app.models.clothing_item import ClothingItem  # type: ignore
    from app.models.outfit import Outfit  # type: ignore
    from app.models.wear_record import WearRecord  # type: ignore
    from app.models.outfit_copy import OutfitCopy  # type: ignore
    from app.models.weather_alert import WeatherAlert  # type: ignore
    from app.storage import UPLOAD_ROOT  # type: ignore
    import shutil
    with SessionLocal() as db:
        u = db.scalar(__import__("sqlalchemy").select(User).where(User.email == EMAIL))
        if u:
            uid = u.id
            for model in (WearRecord, WeatherAlert, Outfit, ClothingItem):
                db.query(model).filter(model.user_id == uid).delete()
            # OutfitCopy.user_id is implied via source_outfit; delete copies
            # of THIS user's outfits (as source) and copies THEY made (as copier).
            from app.models.outfit import Outfit as _O
            my_outfit_ids = [oid for (oid,) in db.query(_O.id).filter(_O.user_id == uid).all()]
            if my_outfit_ids:
                db.query(OutfitCopy).filter(OutfitCopy.source_outfit_id.in_(my_outfit_ids)).delete(synchronize_session=False)
                db.query(OutfitCopy).filter(OutfitCopy.copier_user_id == uid).delete(synchronize_session=False)
            db.commit()
            user_dir = UPLOAD_ROOT / uid
            if user_dir.exists():
                shutil.rmtree(user_dir)
            print(f"  wiped data + uploads for {uid}")
        else:
            print("  no prior data")
    # login again to refresh cookies after the wipe (delete queries don't
    # touch the session, but the user object is still cached client-side)
    c.post("/auth/login", {"email": EMAIL, "password": PASSWORD})
    c.refresh_csrf()

    print(f"\n== create {len(ITEMS)} clothing items ==")
    import hashlib as _h
    created_items: list[dict] = []
    for idx, it in enumerate(ITEMS):
        it_clean = {k: v for k, v in it.items() if not k.endswith("_disp")}
        png = make_png(_COLOURS[idx % len(_COLOURS)])
        mp = {**it_clean, "file": ("item.png", png, "image/png")}
        png_hash = _h.sha256(png).hexdigest()[:12]
        r = c.post("/clothing-items", multipart=mp)
        created_items.append(r)
        print(f"  + {it['name']:18s} [{it['category']:6s}] -> {r['id'][:8]}  (png_hash={png_hash})")

    print(f"\n== create {len(OUTFITS)} outfits ==")
    created_outfits: list[dict] = []
    for o in OUTFITS:
        items = by_name(created_items, *o["items"])
        body = {
            "name": o["name"],
            "item_ids": [i["id"] for i in items],
            "occasion": o["occasion"],
            "seasons": o["seasons"],
        }
        r = c.post("/outfits", body)
        created_outfits.append({"_name": o["name"], **r})
        print(f"  + {o['name']:14s} ({len(items)} 件) -> {r['id'][:8]}")

    print(f"\n== create {len(WEAR_RECORDS)} wear records ==")
    by_outfit = {o["_name"]: o for o in created_outfits}
    wear_record_ids: list[str] = []
    for oname, date in WEAR_RECORDS:
        oid = by_outfit[oname]["id"]
        r = c.post("/wear-records", {"outfit_id": oid, "date": date})
        wear_record_ids.append(r["id"])
    print(f"  done: {len(wear_record_ids)} records created")

    print("\n== publish 2 outfits to plaza ==")
    for o in created_outfits[:2]:
        r = c.post(f"/outfits/{o['id']}/publish")
        print(f"  published: {o['_name']} (published_at={r.get('published_at')[:10]})")

    print("\n== save 6/19 wear record as new outfit (11.4 feature) ==")
    # wear record for 6/19 is index 1
    wr_jun19 = wear_record_ids[1]
    new_outfit = c.post(
        f"/outfits/from-wear-record/{wr_jun19}",
        {"name": "逛街复刻", "occasion": "出门", "seasons": ["summer"]},
    )
    print(f"  cloned into: {new_outfit['name']} (id={new_outfit['id'][:8]})")

    # Sanity
    print("\n== sanity check ==")
    wardrobe = c.get("/clothing-items?status=confirmed&page_size=100")
    print(f"  wardrobe has {wardrobe['total']} confirmed items")
    outfits_list = c.get("/outfits?page_size=100")
    print(f"  has {outfits_list['total']} outfits")
    history = c.get("/wear-records/calendar?month=2026-06")
    worn_days = sum(1 for d in history["days"] if d.get("records"))
    print(f"  June 2026: {worn_days} days with wear records")

    # --- extra demo data: soft-deletes + a weather alert -----------------
    # These exercise the "deleted" placeholders in wear history
    # (issue 11 / 12) and populate the inbox.
    print("\n== extra: soft-delete 1 item + 1 outfit, inject 1 weather alert ==")
    from datetime import datetime, timezone
    import uuid
    with SessionLocal() as db:
        # 1) soft-delete a bottom that's part of an outfit worn on 5/31
        target_item = next(
            (it for it in created_items if it["name"] == "黑色运动短裤"), None
        )
        if target_item:
            db.query(ClothingItem).filter(ClothingItem.id == target_item["id"]).update(
                {ClothingItem.deleted_at: datetime.now(timezone.utc)}
            )
            print(f"  soft-deleted item: 黑色运动短裤 ({target_item['id'][:8]})")

        # 2) soft-delete an outfit that's been worn (5/30 穿的是 深秋上课)
        target_outfit = next(
            (o for o in created_outfits if o["_name"] == "深秋上课"), None
        )
        if target_outfit:
            db.query(Outfit).filter(Outfit.id == target_outfit["id"]).update(
                {Outfit.deleted_at: datetime.now(timezone.utc)}
            )
            print(f"  soft-deleted outfit: 深秋上课 ({target_outfit['id'][:8]})")

        # 3) inject a weather alert (cold drop) so the inbox is non-empty.
        # The candidate_json is the shape the inbox view expects — a single
        # outfit recommendation with the four-axis score breakdown.
        from app.models.weather_alert import WeatherAlert as _WA
        alert = _WA(
            id=str(uuid.uuid4()),
            user_id=me["id"],
            direction="cold_drop",
            temp_at_push=24.0,
            temp_now=14.0,
            delta=-10.0,
            message="今天比上次冷 10°C,加件外套。",
            candidate_json={
                "id": "cand-0",
                "outfit": {
                    "id": "preview",
                    "name": "初秋周末",
                    "item_ids": [it["id"] for it in created_items
                                 if it["name"] in ("杏色圆领针织衫", "黑色直筒休闲裤",
                                                   "棕色马丁靴", "灰色拉链卫衣外套")],
                },
                "total": 78.0,
                "breakdown": {"color": 80, "occasion": 85, "novelty": 70, "cold_outer": 90},
                "notes": "color 协调 + occasion 匹配 + novelty 久未穿 + cold_outer 微凉有外套",
            },
            created_at=datetime(2026, 6, 19, 8, 30, tzinfo=timezone.utc),
        )
        db.add(alert)
        db.commit()
        print(f"  injected weather alert (cold_drop, 19 早上 8:30)")

    print("\n== done ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
