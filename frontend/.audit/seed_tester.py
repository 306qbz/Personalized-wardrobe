"""Seed the tester account with a small but functional wardrobe via the API.
This lets the audit script focus on UI/UX rather than fighting the
form-submit quirks of the add-clothing page.
"""
import base64
import json
import struct
import sys
import urllib.error
import urllib.request
import zlib
from http.cookiejar import CookieJar

API = "http://127.0.0.1:8000"
EMAIL = "tester@example.com"
PASSWORD = "Tester2026!"


def png(rgb):
    tag = lambda t, d: (struct.pack(">I", len(d)) + t + d
                        + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF))
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00" + bytes(rgb), 9)
    return sig + tag(b"IHDR", ihdr) + tag(b"IDAT", idat) + tag(b"IEND", b"")


class C:
    def __init__(self):
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.csrf = None
    def req(self, method, path, *, json_body=None, multipart=None):
        url = API + path
        h = {}
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode()
            h["Content-Type"] = "application/json"
        elif multipart is not None:
            b = "----seed123"
            lines = []
            for k, v in multipart.items():
                if isinstance(v, tuple):
                    fn, fb, ct = v
                    lines.append(f"--{b}\r\n".encode())
                    lines.append(f'Content-Disposition: form-data; name="{k}"; filename="{fn}"\r\n'.encode())
                    lines.append(f"Content-Type: {ct}\r\n\r\n".encode())
                    lines.append(fb); lines.append(b"\r\n")
                else:
                    lines.append(f"--{b}\r\n".encode())
                    lines.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
                    lines.append(str(v).encode()); lines.append(b"\r\n")
            lines.append(f"--{b}--\r\n".encode())
            data = b"".join(lines)
            h["Content-Type"] = f"multipart/form-data; boundary={b}"
        if method != "GET" and self.csrf:
            h["X-CSRF-Token"] = self.csrf
        r = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with self.opener.open(r) as resp:
                body = resp.read()
        except urllib.error.HTTPError as e:
            body = e.read()
            raise RuntimeError(f"{method} {path} -> {e.code}: {body[:300].decode('utf-8', 'replace')}")
        return json.loads(body) if body else {}
    def get(self, p): return self.req("GET", p)
    def post(self, p, j=None, *, multipart=None): return self.req("POST", p, json_body=j, multipart=multipart)


c = C()
# log in
c.post("/auth/login", {"email": EMAIL, "password": PASSWORD})
c.csrf = c.get("/auth/csrf")["message"]
me = c.get("/auth/me")
uid = me["id"]
print(f"user: {uid}")

# wipe any prior data
from app.database import SessionLocal
sys.path.insert(0, "D:/Personalized wardrobe/backend")
import sqlalchemy as sa
from app.models.clothing_item import ClothingItem
from app.models.outfit import Outfit
from app.models.wear_record import WearRecord
from app.models.outfit_copy import OutfitCopy
from app.models.weather_alert import WeatherAlert
from app.models.user import User
from app.storage import UPLOAD_ROOT
import shutil
with SessionLocal() as db:
    u = db.scalar(sa.select(User).where(User.email == EMAIL))
    uid2 = u.id
    for m in (WearRecord, WeatherAlert, Outfit, ClothingItem):
        db.query(m).filter(m.user_id == uid2).delete()
    db.commit()
    d = UPLOAD_ROOT / uid2
    if d.exists(): shutil.rmtree(d)
print("wiped")

# add items: 3 tops, 2 bottoms, 2 shoes, 1 outer
ITEMS = [
    ("白色基础圆领T恤", "top", "white", "summer", (245, 245, 240)),
    ("黑色印花T恤", "top", "black", "summer", (28, 28, 30)),
    ("蓝色条纹衬衫", "top", "blue", "summer", (90, 130, 175)),
    ("深蓝牛仔裤", "bottom", "blue", "summer,autumn", (50, 70, 110)),
    ("卡其短裤", "bottom", "khaki", "summer", (200, 180, 140)),
    ("白色帆布鞋", "shoe", "white", "summer", (250, 250, 250)),
    ("黑色运动鞋", "shoe", "black", "summer,autumn", (35, 35, 38)),
    ("牛仔外套", "outer", "blue", "spring,autumn", (90, 110, 140)),
]
items = []
for i, (name, cat, color, seasons, rgb) in enumerate(ITEMS):
    mp = {"name": name, "category": cat, "color_primary": color, "seasons": seasons,
          "thickness": 1, "file": (f"item{i}.png", png(rgb), "image/png")}
    r = c.post("/clothing-items", multipart=mp)
    items.append({"_name": name, **r})
    print(f"  + {name} ({cat})")

# 2 outfits
for oname, inames, occ, seasons in [
    ("日常上课", ["白色基础圆领T恤", "深蓝牛仔裤", "白色帆布鞋", "牛仔外套"], "上班", ["summer"]),
    ("周末逛街", ["黑色印花T恤", "卡其短裤", "白色帆布鞋"], "休闲", ["summer"]),
]:
    oitems = [next(x for x in items if x["_name"] == n) for n in inames]
    r = c.post("/outfits", {"name": oname, "item_ids": [i["id"] for i in oitems],
                             "occasion": occ, "seasons": seasons})
    print(f"  + outfit {oname}")

# 1 wear record (today = 2026-06-20)
outfit_id = c.get("/outfits?page_size=5")["items"][0]["id"]
wr = c.post("/wear-records", {"outfit_id": outfit_id, "date": "2026-06-20"})
print(f"  + wear record {wr['id'][:8]}")

# 1 weather alert
import uuid
from datetime import datetime, timezone
with SessionLocal() as db:
    a = WeatherAlert(
        id=str(uuid.uuid4()),
        user_id=uid2,
        direction="heat_spike",
        temp_at_push=18.0,
        temp_now=27.0,
        delta=9.0,
        message="今天比上次热 9°C,可以减件衣服。",
        candidate_json=None,
        created_at=datetime(2026, 6, 20, 7, 30, tzinfo=timezone.utc),
    )
    db.add(a); db.commit()
print("  + 1 weather alert")
print("done")
