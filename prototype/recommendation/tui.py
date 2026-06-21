"""Throwaway TUI shell over the recommendation module.

State lives in memory. Run from the repo root:

    python prototype/recommendation/tui.py
"""
import os
import sys
from datetime import date
from typing import List, Optional

# ANSI helpers
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RESET = "\x1b[0m"
CLEAR = "\x1b[2J\x1b[H"

from .model import (
    Season, Category, Occasion, WeatherBand, WeatherContext, RecommendContext,
    CandidateOutfit, WearRecord, ClothingItem,
)
from .recommendation import (
    band_for_temperature, recommend, score_outfit, infer_season,
)
from .demo_data import demo_wardrobe, demo_history


WEATHER_PRESETS: List[tuple] = [
    ("严寒 0°C",  -3,  WeatherBand.FREEZING),
    ("冷 5°C",     5,  WeatherBand.COLD),
    ("适中 15°C", 15,  WeatherBand.MILD),
    ("暖 24°C",   24,  WeatherBand.WARM),
    ("热 32°C",   32,  WeatherBand.HOT),
]


class State:
    def __init__(self) -> None:
        self.wardrobe: List[ClothingItem] = demo_wardrobe()
        self.history: List[WearRecord] = demo_history()
        self.weather_idx: int = 2  # 适中 15°C
        self.occasion: Occasion = Occasion.WORK
        self.season: Season = Season.SUMMER  # matches the demo target_date
        self.target_date: date = date(2026, 6, 19)
        self.results: List[CandidateOutfit] = []
        self.selected: int = 0
        self.message: str = ""

    def ctx(self) -> RecommendContext:
        _, temp, band = WEATHER_PRESETS[self.weather_idx]
        return RecommendContext(
            weather=WeatherContext(temperature=temp, band=band),
            occasion=self.occasion,
            season=self.season,
            target_date=self.target_date,
        )

    def cycle_weather(self) -> None:
        self.weather_idx = (self.weather_idx + 1) % len(WEATHER_PRESETS)
        name, _, _ = WEATHER_PRESETS[self.weather_idx]
        self.message = f"weather → {name}"

    def cycle_occasion(self) -> None:
        order = list(Occasion)
        i = order.index(self.occasion)
        self.occasion = order[(i + 1) % len(order)]
        self.message = f"occasion → {self.occasion.value}"

    def cycle_season(self) -> None:
        order = list(Season)
        i = order.index(self.season)
        self.season = order[(i + 1) % len(order)]
        self.message = f"season → {self.season.value}"

    def generate(self) -> None:
        self.results = recommend(self.wardrobe, self.ctx(), self.history, k=5)
        self.selected = 0
        if self.results:
            top = self.results[0]
            self.message = f"generated {len(self.results)} candidates; top score {top.score:+.1f}"
        else:
            self.message = "no candidates — wardrobe too thin for this context"

    def wear_selected(self) -> None:
        if not self.results:
            self.message = "nothing to mark — generate first"
            return
        c = self.results[self.selected]
        ids = {i.id for i in c.items}
        self.history.append(WearRecord(date=self.target_date, item_ids=ids))
        self.message = f"wore {', '.join(sorted(ids))} on {self.target_date}"

    def reset(self) -> None:
        self.wardrobe = demo_wardrobe()
        self.history = demo_history()
        self.results = []
        self.message = "reset to demo wardrobe + history"


def render(s: State) -> str:
    name, temp, band = WEATHER_PRESETS[s.weather_idx]
    out: List[str] = []
    out.append(CLEAR)
    out.append(f"{BOLD}Personalized Wardrobe — Recommendation Prototype{RESET}")
    out.append(f"{DIM}THROWAWAY — not the real app{RESET}")
    out.append("")

    # ---- Context ----
    out.append(f"{BOLD}Context{RESET}")
    out.append(f"  date     {s.target_date}")
    out.append(f"  weather  {name}  (band={band.value})")
    out.append(f"  season   {s.season.value}")
    out.append(f"  occasion {s.occasion.value}")
    out.append("")

    # ---- Wardrobe summary ----
    out.append(f"{BOLD}Wardrobe{RESET} ({len(s.wardrobe)} items)")
    by_cat: dict = {}
    for i in s.wardrobe:
        by_cat.setdefault(i.category.value, []).append(i)
    for cat in Category:
        n = len(by_cat.get(cat.value, []))
        marker = "  " if n == 0 else f"  {n}"
        out.append(f"{marker}  {cat.value}")
    out.append("")

    # ---- History ----
    out.append(f"{BOLD}Wear history{RESET} ({len(s.history)} records)")
    for r in sorted(s.history, key=lambda r: r.date, reverse=True)[:5]:
        out.append(f"  {r.date}  {', '.join(sorted(r.item_ids))}")
    out.append("")

    # ---- Results ----
    out.append(f"{BOLD}Recommendations{RESET}")
    if not s.results:
        out.append(f"  {DIM}(press [g] to generate){RESET}")
    else:
        for idx, c in enumerate(s.results):
            mark = "→" if idx == s.selected else " "
            names = " + ".join(f"{i.id}:{i.name}" for i in c.items)
            out.append(f"  {mark} {idx+1}. {DIM}score{RESET} {c.score:+6.1f}  {names}")
    out.append("")

    # ---- Selected breakdown ----
    if s.results:
        c = s.results[s.selected]
        out.append(f"{BOLD}Score breakdown{RESET} for #{s.selected+1}")
        for k, v in c.breakdown.items():
            if k == "_notes":
                out.append(f"  {DIM}{v}{RESET}")
            else:
                out.append(f"  {k:<12} {v:+6.2f}")
        out.append("")

    # ---- Message ----
    if s.message:
        out.append(f"{BOLD}>{RESET} {s.message}")
        out.append("")

    # ---- Keys ----
    out.append(
        f"{BOLD}[w]{RESET} weather   {BOLD}[o]{RESET} occasion   {BOLD}[s]{RESET} season   {BOLD}[g]{RESET} generate   "
        f"{BOLD}[1-5]{RESET} select   {BOLD}[a]{RESET} wear   "
        f"{BOLD}[r]{RESET} reset   {BOLD}[q]{RESET} quit"
    )
    return "\n".join(out)


def main() -> int:
    s = State()
    print(render(s))
    while True:
        try:
            ch = input("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0
        if ch == "q":
            return 0
        elif ch == "w":
            s.cycle_weather()
        elif ch == "o":
            s.cycle_occasion()
        elif ch == "s":
            s.cycle_season()
        elif ch == "g":
            s.generate()
        elif ch == "a":
            s.wear_selected()
        elif ch == "r":
            s.reset()
        elif ch in {"1", "2", "3", "4", "5"}:
            i = int(ch) - 1
            if 0 <= i < len(s.results):
                s.selected = i
        print(render(s))


if __name__ == "__main__":
    sys.exit(main())
