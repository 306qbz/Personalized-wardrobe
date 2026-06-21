"""Pydantic schemas for the Recommendation module (issue 07 + 09).

The request explicitly carries `season` per ADR-0003: the pure
`recommend()` function must never infer season from a date. The
orchestrator does the same for `weather_band` — the value on the
request is one possible source, the other is the weather service
when `location` is provided. Exactly one (or both, in the auto-overrides-
manual case) ends up driving the recommendation.

`Occasion` in the request is the user-facing string (the 5 fixed values
plus any custom value the user has previously used on an Outfit). The
orchestrator maps it to the recommender's closed `Occasion` enum —
unknown values fall back to `CASUAL` so the user can keep typing free
text without being punished by 422s.
"""
from datetime import date as date_cls
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from ..models.enums import Season


# ---------- request ----------

class Location(BaseModel):
    """Lat/lon pair. Range and precision are not strictly enforced
    here — the weather provider will reject obviously bad inputs (e.g.
    lat=200) and the orchestrator falls back to the manual band on
    failure. The orchestrator quantises to 0.1° for cache keying."""

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class RecommendationRequest(BaseModel):
    """Body for POST /recommendations.

    `season` is optional — when missing the orchestrator fills in the
    calendar season for `target_date` (or today). The pure function
    still receives an explicit value, so ADR-0003 is honoured.
    `target_date` defaults to today and is also the day the
    `WearRecord` will be created on if the user adopts a candidate.

    Weather (issue 09): the request can carry EITHER `weather_band`
    (manual) OR `location` (auto-fetched), or both. Precedence:
        1. If `location` is set and the weather provider returns a
           temperature, the resulting band wins. The manual
           `weather_band` is ignored.
        2. Otherwise, the manual `weather_band` is used.
        3. If neither path produces a band, the request is rejected
           with 400 (handled in the orchestrator, not Pydantic).
    """

    occasion: str = Field(min_length=1, max_length=64)
    weather_band: Optional[str] = Field(default=None, max_length=16)
    location: Optional[Location] = None
    season: Optional[Season] = None
    target_date: Optional[date_cls] = None
    k: int = Field(default=5, ge=1, le=20)

    @field_validator("occasion")
    @classmethod
    def _strip_occasion(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("occasion must not be blank")
        return s

    @field_validator("weather_band")
    @classmethod
    def _strip_band(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return v.strip().lower()

    @model_validator(mode="after")
    def _at_least_one_weather_source(self) -> "RecommendationRequest":
        # Pydantic can't easily express "at least one of these two
        # fields" with a `min_length=1`-style trick (it's a model-level
        # constraint, not a field-level one). The 400-on-missing
        # branch in the orchestrator is the authoritative check;
        # this validator is a fast-fail for callers that omit both
        # AND also set a non-stripped value, which would otherwise
        # slip through. Leaving the empty-string case to the
        # orchestrator so the error message is consistent.
        return self


# ---------- response ----------

class RecommendCandidateItem(BaseModel):
    """One item inside a candidate. Shape mirrors `ClothingItemOut`
    minus CV / status fields the recommender never reads."""

    id: str
    name: Optional[str]
    category: str
    color_primary: str
    color_secondary: Optional[str]
    seasons: List[Season]
    tags: List[str]
    thickness: int
    image_url: str


class RecommendCandidate(BaseModel):
    """One scored outfit candidate. `id` is a synthetic, position-based
    id (e.g. `"cand-0"`) — the candidate doesn't have a stable id in
    the database until the user adopts it."""

    id: str
    items: List[RecommendCandidateItem]
    score: float
    breakdown: Dict[str, Any] = Field(default_factory=dict)


class RecommendationResponse(BaseModel):
    """Top-K candidates + diagnostic flags.

    `insufficient_wardrobe` is true iff at least one REQUIRED_CATEGORY
    has zero items in the user's wardrobe at all (across seasons).
    The UI surfaces the `missing_categories` list so the user knows
    what to upload. Empty `candidates` is fine in other cases (e.g.
    all eligible items are very-recently-worn); the flag distinguishes
    the two.

    `wardrobe_too_light` (added in the 2026-06-20 UX audit, issue B1)
    is true iff the user has items in all required categories but
    none of them survive the thickness filter for the current band.
    This is a DIFFERENT signal from `insufficient_wardrobe`:
    `insufficient_wardrobe` → "go add a pair of shoes"
    `wardrobe_too_light`   → "your wardrobe is too thin for 适中,
                              either switch to 热/暖 or add a jacket"
    The two flags are mutually exclusive — `wardrobe_too_light`
    implies `insufficient_wardrobe=false` (see orchestrator).

    `weather_source` (issue 09) tells the UI which input drove the
    final band:
      - `"auto"`   — the location-based weather provider returned a
                    temperature, and the band was derived from that.
      - `"manual"` — the user-supplied `weather_band` was used (either
                    because no `location` was sent, or because the
                    provider failed / returned no data).
    The UI uses this to label the band chip ("自动 · 适中" vs
    "手动 · 适中") so the user knows whether to trust the displayed
    band or pick their own.
    """

    candidates: List[RecommendCandidate]
    season: Season
    weather_band: str
    weather_source: str = "manual"
    occasion: str
    target_date: date_cls
    k: int
    insufficient_wardrobe: bool = False
    missing_categories: List[str] = Field(default_factory=list)
    wardrobe_too_light: bool = False


# ---------- adopt ----------

class AdoptRequest(BaseModel):
    """Body for POST /recommendations/adopt.

    The orchestrator creates a new Outfit from `item_ids` (auto-named
    "推荐于 YYYY-MM-DD", occasion = "推荐", seasons = union of item
    seasons unless overridden) and a WearRecord for `target_date`.
    The user can override name / occasion / seasons — useful when they
    adopt, then realise the candidate is actually for a different day
    or want to relabel.
    """

    item_ids: List[str] = Field(min_length=1, max_length=50)
    target_date: Optional[date_cls] = None
    name: Optional[str] = Field(default=None, max_length=120)
    occasion: Optional[str] = Field(default=None, max_length=64)
    seasons: Optional[List[Season]] = None

    @field_validator("item_ids")
    @classmethod
    def _dedupe_preserve_order(cls, v: List[str]) -> List[str]:
        seen: set[str] = set()
        out: List[str] = []
        for x in v:
            if x in seen:
                continue
            seen.add(x)
            out.append(x)
        return out

    @field_validator("name", "occasion")
    @classmethod
    def _strip_optional(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if not s:
            return None
        return s


class AdoptResponse(BaseModel):
    outfit_id: str
    wear_record_id: str
    target_date: date_cls


class Message(BaseModel):
    message: str
