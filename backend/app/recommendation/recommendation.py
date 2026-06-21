"""Pure recommendation logic — no I/O, no terminal code.

Lifted from `prototype/recommendation/recommendation.py`. The pure-function
contract is unchanged (ADR-0003): `recommend(wardrobe, context, history, k)`
takes an explicit `Season` and `WeatherBand` on the context. The
orchestrator is responsible for fetching the data and translating ORM rows
into these dataclasses.

Removed from the prototype:
  - `infer_season(date)` — season is explicit (ADR-0003).
  - `band_for_temperature(t)` — the orchestrator takes `WeatherBand`
    directly. Temperature → band conversion would belong to a weather
    service (issue 09), not the recommendation engine.
"""
from datetime import timedelta
from typing import Dict, List, Tuple

from . import (
    Category,
    ClothingItem,
    NEUTRAL_COLORS,
    Occasion,
    OPTIONAL_CATEGORIES,
    REQUIRED_CATEGORIES,
    RecommendContext,
    Season,
    WeatherBand,
    WearRecord,
    CandidateOutfit,
)


# Thickness range (inclusive) acceptable for each weather band.
# Used as a floor: inner layers must be at least as thick as the band's
# lower bound (no T-shirts in freezing weather); outers follow a separate
# rule (see `filter_by_thickness`).
BAND_THICKNESS_RANGE: Dict[WeatherBand, Tuple[int, int]] = {
    WeatherBand.HOT: (1, 1),
    WeatherBand.WARM: (1, 2),
    WeatherBand.MILD: (2, 2),
    WeatherBand.COLD: (2, 3),
    WeatherBand.FREEZING: (3, 3),
}


def filter_by_season(items: List[ClothingItem], season: Season) -> List[ClothingItem]:
    return [i for i in items if season in i.seasons]


def filter_by_thickness(
    items: List[ClothingItem], band: WeatherBand
) -> List[ClothingItem]:
    """Filter items by suitability for a weather band.

    Rule of thumb:
    - Inner layers (top/bottom/shoe/bag/accessory): must be at least as thick
      as the band's lower bound (i.e. no T-shirts in freezing weather), but
      can be thicker (oversized knit on a hot day is fine to filter, but a
      coat on a cold day shouldn't be excluded for being "too warm").
    - Outer: in cold/freezing, must be present and at least thickness 2;
      in warm/mild/hot, outers of any thickness are allowed (people skip them).
    """
    lo, _ = BAND_THICKNESS_RANGE[band]
    out: List[ClothingItem] = []
    for i in items:
        if i.category == Category.OUTER:
            if band in (WeatherBand.COLD, WeatherBand.FREEZING):
                if i.thickness >= 2:
                    out.append(i)
            else:
                out.append(i)
        else:
            if i.thickness >= lo:
                out.append(i)
    return out


def group_by_category(
    items: List[ClothingItem],
) -> Dict[Category, List[ClothingItem]]:
    groups: Dict[Category, List[ClothingItem]] = {c: [] for c in Category}
    for i in items:
        groups[i.category].append(i)
    return groups


def _cartesian(groups_lists: List[List[ClothingItem]]) -> List[Tuple[ClothingItem, ...]]:
    """Cartesian product over a list of lists. Empty list -> empty result."""
    if not groups_lists:
        return []
    result: List[Tuple[ClothingItem, ...]] = [()]
    for grp in groups_lists:
        result = [t + (g,) for t in result for g in grp]
    return result


def generate_candidates(
    groups: Dict[Category, List[ClothingItem]],
) -> List[List[ClothingItem]]:
    """Enumerate all outfit candidates. Required categories are mandatory;
    optional categories are filled independently and combined.

    To keep the candidate count manageable, optional categories are capped
    at 1 item per category (no bag+shoe combos, etc.).
    """
    required_lists = [groups[c] for c in REQUIRED_CATEGORIES]
    if any(len(lst) == 0 for lst in required_lists):
        return []
    required_combos = _cartesian(required_lists)

    optional_per_category: Dict[Category, List[List[ClothingItem]]] = {}
    for c in OPTIONAL_CATEGORIES:
        if groups[c]:
            # [ [] (skip) , [item1], [item2], ... ]
            optional_per_category[c] = [[]] + [[i] for i in groups[c]]
        else:
            optional_per_category[c] = [[]]

    optional_lists = list(optional_per_category.values())
    # Each element of optional_lists is itself a list of ClothingItem-or-[].
    # _cartesian produces tuples of those; we then flatten to a single list.
    optional_combos = _cartesian(optional_lists)

    candidates: List[List[ClothingItem]] = []
    for req in required_combos:
        for opt in optional_combos:
            # opt is a tuple of (list of ClothingItem), one per optional category
            flat = list(req) + [it for sublist in opt for it in sublist]
            candidates.append(flat)
    return candidates


# ---------- Scoring ----------

def _all_colors(items: List[ClothingItem]) -> List[str]:
    out: List[str] = []
    for i in items:
        out.append(i.color.primary)
        if i.color.secondary:
            out.append(i.color.secondary)
    return out


def score_color_harmony(items: List[ClothingItem]) -> Tuple[float, str]:
    """Higher = better harmony. Range roughly [-30, +20]."""
    colors = _all_colors(items)
    if not colors:
        return 0.0, "no-colors"

    neutrals = [c for c in colors if c in NEUTRAL_COLORS]
    vivids = [c for c in colors if c not in NEUTRAL_COLORS]

    # All neutral — safe, mildly rewarded
    if not vivids:
        return 8.0, "all-neutral"

    # Multiple vivids — likely clashing
    if len(vivids) >= 2:
        # Same vivid color (deep + light of same) is OK
        base_set = {v.rstrip("深浅亮暗") for v in vivids}
        if len(base_set) == 1:
            return 6.0, "same-vivid-family"
        return -25.0, f"clash:{','.join(sorted(set(vivids)))}"

    # Exactly one vivid, rest neutral — ideal
    return 15.0, "one-vivid-on-neutral"


def score_occasion_fit(
    items: List[ClothingItem], occasion: "Occasion"
) -> Tuple[float, str]:
    """Tag-based occasion match. Range [-15, +15]."""
    all_tags: set = set()
    for i in items:
        all_tags |= i.tags

    if not all_tags:
        # No tags: mildly penalise occasion-specific requests
        if occasion in (Occasion.WORK, Occasion.FORMAL):  # noqa: F821
            return -5.0, "no-tags-for-formal-occasion"
        return 0.0, "no-tags"

    style_tags = {t for t in all_tags if t in {
        "正式", "商务", "街头", "运动", "休闲", "甜美", "暗黑", "复古", "极简", "约会"
    }}
    if not style_tags:
        return 0.0, "no-style-tags"

    # Crude matching: does any item's tag match the occasion?
    occasion_to_tag = {
        Occasion.WORK: {"正式", "商务", "极简"},  # noqa: F821
        Occasion.FORMAL: {"正式", "商务"},  # noqa: F821
        Occasion.SPORT: {"运动", "街头"},  # noqa: F821
        Occasion.CASUAL: {"休闲", "街头"},  # noqa: F821
        Occasion.DATE: {"甜美", "约会", "极简"},  # noqa: F821
    }
    wanted = occasion_to_tag.get(occasion, set())
    if style_tags & wanted:
        return 12.0, f"tag-match:{','.join(sorted(style_tags & wanted))}"
    return -8.0, f"tag-mismatch:{','.join(sorted(style_tags))}"


def score_novelty(
    items: List[ClothingItem], history: List[WearRecord], today
) -> Tuple[float, str]:
    """Penalise items worn in the last 7 days, reward items not worn in 30 days.

    `today` is the request date (passed in by the orchestrator, NOT
    `date.today()` — the prototype hardcoded a `+5 day` synthetic today
    which made the 7-day window sensitive to demo timing; the real
    version uses the request's `target_date` for deterministic
    results).
    """
    if not history:
        return 5.0, "no-history"

    last7 = today - timedelta(days=7)
    last30 = today - timedelta(days=30)

    recent_hits = 0
    older_hits = 0
    unseen = 0
    for it in items:
        worn_dates = [r.date for r in history if it.id in r.item_ids]
        if not worn_dates:
            unseen += 1
            continue
        last_worn = max(worn_dates)
        if last_worn >= last7:
            recent_hits += 1
        elif last_worn < last30:
            older_hits += 1

    score = unseen * 3.0 + older_hits * 2.0 - recent_hits * 8.0
    breakdown = f"unseen={unseen} older={older_hits} recent={recent_hits}"
    return score, breakdown


def score_outfit(
    items: List[ClothingItem],
    context: RecommendContext,
    history: List[WearRecord],
) -> CandidateOutfit:
    c_score, c_note = score_color_harmony(items)
    o_score, o_note = score_occasion_fit(items, context.occasion)
    n_score, n_note = score_novelty(items, history, context.target_date)

    # Bonus: outerwear in cold weather
    has_outer = any(i.category == Category.OUTER for i in items)
    cold_bonus = 5.0 if (has_outer and context.weather.band in (WeatherBand.COLD, WeatherBand.FREEZING)) else 0.0
    cold_note = "outer-in-cold" if cold_bonus else "no-outer-bonus"

    total = c_score + o_score + n_score + cold_bonus
    return CandidateOutfit(
        items=items,
        score=total,
        breakdown={
            "color": c_score,
            "occasion": o_score,
            "novelty": n_score,
            "cold_outer": cold_bonus,
            "_notes": f"{c_note} | {o_note} | {n_note} | {cold_note}",
        },
    )


def recommend(
    wardrobe: List[ClothingItem],
    context: RecommendContext,
    history: List[WearRecord],
    k: int = 5,
) -> List[CandidateOutfit]:
    eligible = filter_by_season(wardrobe, context.season)
    eligible = filter_by_thickness(eligible, context.weather.band)

    groups = group_by_category(eligible)
    candidates = generate_candidates(groups)

    scored = [score_outfit(c, context, history) for c in candidates]
    # Stable: higher score first; ties broken by smaller item-id sum for determinism
    scored.sort(key=lambda o: (-o.score, tuple(sorted(i.id for i in o.items))))
    return scored[:k]
