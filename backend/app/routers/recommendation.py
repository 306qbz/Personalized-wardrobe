"""Recommendation orchestrator — keeps the pure recommend() function
isolated from I/O.

The split is deliberate (ADR-0003 + prototype discipline):
  - `app.recommendation.recommendation` is pure: takes dataclasses in,
    returns `CandidateOutfit` list, no DB / HTTP / datetime.now().
  - This module is the orchestrator: it loads the wardrobe + history
    from the DB, maps ORM rows into the dataclasses, calls the pure
    function, and shapes the HTTP response.

The HTTP handlers in this module are thin shells: they parse the
request, resolve the weather source, then call `run_recommendation()`
for the heavy lifting. The helper is also used by
`app.routers.inbox._maybe_create_alert` (issue 10.3) to attach a
candidate to a freshly-created weather alert without a second HTTP
round-trip.

Endpoints
---------
POST /recommendations
    Returns Top-K (default 5) candidate outfits for `season` ×
    `weather_band` × `occasion` on `target_date`. The response also
    surfaces `insufficient_wardrobe` and `missing_categories` so the
    UI can show "再录入几件 X 就能推荐啦" instead of just an empty list.

POST /recommendations/adopt
    One-tap "今天穿这套": creates a new Outfit from the chosen
    `item_ids` and a WearRecord for `target_date`. The outfit is
    auto-named "推荐于 YYYY-MM-DD", occasion = "推荐", and seasons =
    union of the items' seasons (the user can override any of these
    in the request).

Both endpoints use the request-scoped DB session and the same auth
dependency as the rest of the API. The pure module does NOT need to
know about sessions, users, or HTTP — that's the contract.
"""
import uuid
from datetime import date as date_cls, timedelta
from typing import Dict, List, Set, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ClothingItem, Outfit, Season, User, WearRecord
from ..recommendation import (
    Category,
    Color,
    RecommendContext,
    REQUIRED_CATEGORIES,
    Season as RecSeason,
    WeatherBand,
    WeatherContext,
    WearRecord as RecWearRecord,
)
from ..recommendation.recommendation import (
    filter_by_season,
    filter_by_thickness,
    recommend as pure_recommend,
)
from ..schemas.recommendation import (
    AdoptRequest,
    AdoptResponse,
    RecommendCandidate,
    RecommendCandidateItem,
    RecommendationRequest,
    RecommendationResponse,
)
from ..recommendation import Occasion as RecOccasion
from ..recommendation import ClothingItem as RecClothingItem
from ..weather import (
    band_for_temperature,
    get_current_temperature,
    weather_provider,
)

router = APIRouter(prefix="/recommendations", tags=["recommendation"])


# ---------- occasion mapping (user-facing → recommender enum) ----------

# The 5 fixed Chinese values plus the lowercase enum values. Anything
# else (custom) falls through to CASUAL — the recommender doesn't need
# to know the user's idiosyncratic labels.
_OCCASION_MAP: Dict[str, RecOccasion] = {
    "上班": RecOccasion.WORK,
    "work": RecOccasion.WORK,
    "正式": RecOccasion.FORMAL,
    "formal": RecOccasion.FORMAL,
    "运动": RecOccasion.SPORT,
    "sport": RecOccasion.SPORT,
    "约会": RecOccasion.DATE,
    "date": RecOccasion.DATE,
    "休闲": RecOccasion.CASUAL,
    "casual": RecOccasion.CASUAL,
}


def _map_occasion(user_occasion: str) -> RecOccasion:
    return _OCCASION_MAP.get(user_occasion.strip().lower(), RecOccasion.CASUAL)


# ---------- season inference (only the orchestrator does this) ----------

def _season_for(d: date_cls) -> Season:
    """Calendar season for `d`. The recommender itself never calls this
    (ADR-0003) — only the API does, as a *default* when the client
    omits `season` from the request. The client can always override."""
    m = d.month
    if m in (3, 4, 5):
        return Season.SPRING
    if m in (6, 7, 8):
        return Season.SUMMER
    if m in (9, 10, 11):
        return Season.AUTUMN
    return Season.WINTER


# ---------- ORM → dataclass mapping ----------

def _to_rec_item(row: ClothingItem) -> RecClothingItem:
    """ClothingItem ORM row → recommendation.ClothingItem dataclass.

    We use a thin mapper rather than the Pydantic schema to avoid
    carrying the `cv_raw_response` / `status` / `source` fields the
    recommender never reads. The recommender cares about identity
    (id), appearance (color), seasonality (seasons), tags, and
    thickness — nothing else.
    """
    return RecClothingItem(
        id=row.id,
        name=row.name or row.id,
        category=Category(row.category),
        color=Color(primary=row.color_primary, secondary=row.color_secondary),
        seasons={Season(s) for s in (row.seasons or [])},
        tags=set(row.tags or []),
        thickness=row.thickness,
    )


def _to_rec_wear_record(
    row: WearRecord, outfit_item_ids: List[str]
) -> RecWearRecord:
    """WearRecord ORM row → recommendation.WearRecord dataclass.

    `outfit_item_ids` is the resolved list of item ids for the
    referenced outfit. We include soft-deleted ids too — the wardrobe
    grid filters those out, so they won't show up in candidates, and
    the novelty signal should be based on the user's actual history
    (not a cleaned-up version of it).
    """
    return RecWearRecord(
        date=row.date,
        item_ids=set(outfit_item_ids),
    )


# ---------- diagnostic ----------


def _resolve_weather_band(
    payload: RecommendationRequest,
) -> Tuple[WeatherBand, str]:
    """Decide which `WeatherBand` drives this request and label the
    source for the response.

    Precedence (issue 09):
      1. `payload.location` + provider returns a temperature → band
         derived from the temperature, source = "auto".
      2. Otherwise, if `payload.weather_band` parses → use it,
         source = "manual".
      3. Otherwise → 400 with a clear message.

    The auto path is best-effort: provider returns None on any
    failure (network, timeout, bad coords, schema drift). We never
    raise out of this helper — failure is silent and the manual
    fallback takes over.
    """
    if payload.location is not None:
        temp = get_current_temperature(
            weather_provider(),
            payload.location.lat,
            payload.location.lon,
        )
        if temp is not None:
            return band_for_temperature(temp), "auto"
        # Fall through to the manual branch.

    if payload.weather_band:
        try:
            return WeatherBand(payload.weather_band), "manual"
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"unknown weather_band {payload.weather_band!r}; "
                    f"expected one of {[b.value for b in WeatherBand]}"
                ),
            )

    # Neither path produced a band — explicit 400 so the UI surfaces
    # the missing input rather than 500ing or returning a wrong-shape
    # response.
    raise HTTPException(
        status_code=400,
        detail=(
            "weather source required: provide either `location` (auto) "
            "or `weather_band` (manual)"
        ),
    )


def _diagnose_wardrobe(
    rec_items: List[RecClothingItem], band: WeatherBand
) -> Tuple[bool, List[Category], bool]:
    """Returns (insufficient, missing_required, wardrobe_too_light).

    Two distinct signals (split in the 2026-06-20 UX audit, issue B1):

    - `insufficient` is true iff the user has **zero items** in some
      required category at all (across all season choices). The
      fix is "go add a pair of shoes" — a category gap the user
      can fill.

    - `wardrobe_too_light` is true iff the user has items in all
      required categories, but NONE of them survive the thickness
      filter for the current band (e.g. all T-shirts in MILD weather).
      The fix is "switch to a warmer band" or "add a jacket" — not
      "add more clothes". This used to be conflated with
      `insufficient`, producing the misleading "衣橱里还差 X / Y / Z"
      message when the wardrobe was just thin.

    The season sweep covers all 4 seasons so a category gap hidden
    by the user's specific season choice still surfaces. Thickness
    is NOT swept across bands — it's a property of the request, not
    the wardrobe, so the user's selected band is what matters.
    """
    # Categories present at all (season-only check — season is intrinsic)
    present_seasonal: Set[Category] = set()
    for it in rec_items:
        for s in RecSeason:
            if filter_by_season([it], s):
                present_seasonal.add(it.category)
                break

    # Categories present at the current band (season + thickness)
    present_current: Set[Category] = set()
    for it in rec_items:
        if not filter_by_thickness([it], band):
            continue
        for s in RecSeason:
            if filter_by_season([it], s):
                present_current.add(it.category)
                break

    missing = [c for c in REQUIRED_CATEGORIES if c not in present_seasonal]
    too_light = (
        not missing
        and bool(present_seasonal & set(REQUIRED_CATEGORIES))
        and not bool(present_current & set(REQUIRED_CATEGORIES))
    )
    return (bool(missing), missing, too_light)


# ---------- orchestrator helper (shared by HTTP + inbox) ----------

def run_recommendation(
    current: User,
    db: Session,
    *,
    occasion: str,
    band: WeatherBand,
    season: Season,
    target_date: date_cls,
    k: int = 5,
) -> List[RecommendCandidate]:
    """Core orchestrator: load wardrobe + history, call pure recommend,
    shape response candidates. No HTTP concerns, no weather provider
    resolution, no last-known-location write — those are HTTP-handler
    responsibilities.

    Used by:
      - `post_recommend` (the HTTP endpoint) — wraps request parsing
        + weather resolution + location persistence around this.
      - `app.routers.inbox._maybe_create_alert` (issue 10.3) — calls
        this once with k=1 to attach a candidate to a fresh weather
        alert. No need to re-load the full response envelope.

    Returns the shaped `RecommendCandidate` list (with `image_url`
    resolved against the user's items). Empty list when the wardrobe
    is insufficient or all candidates are filtered out.
    """
    rec_occasion = _map_occasion(occasion)

    # --- wardrobe ---
    rows = list(
        db.scalars(
            select(ClothingItem).where(
                ClothingItem.user_id == current.id,
                ClothingItem.status == "confirmed",
                ClothingItem.deleted_at.is_(None),
            )
        )
    )
    rec_items = [_to_rec_item(r) for r in rows]
    image_url_by_id: Dict[str, str] = {r.id: r.image_url for r in rows}

    # --- wear history (last 60 days; needs at least 30 to feed the
    #     novelty 30-day reward signal, but the pure function only
    #     looks at last 7 and last 30) ---
    history_cutoff = target_date - timedelta(days=60)
    wear_rows = list(
        db.scalars(
            select(WearRecord)
            .where(
                WearRecord.user_id == current.id,
                WearRecord.date >= history_cutoff,
                WearRecord.date <= target_date,
            )
        )
    )
    outfit_ids = {r.outfit_id for r in wear_rows}
    outfits_by_id: Dict[str, Outfit] = {}
    if outfit_ids:
        for o in db.scalars(select(Outfit).where(Outfit.id.in_(outfit_ids))):
            outfits_by_id[o.id] = o
    history: List[RecWearRecord] = []
    for r in wear_rows:
        outfit = outfits_by_id.get(r.outfit_id)
        if outfit is None:
            continue
        history.append(_to_rec_wear_record(r, list(outfit.item_ids or [])))

    # --- pure call ---
    context = RecommendContext(
        weather=WeatherContext(band=band),
        occasion=rec_occasion,
        season=season,
        target_date=target_date,
    )
    candidates = pure_recommend(
        wardrobe=rec_items,
        context=context,
        history=history,
        k=k,
    )

    return [
        _candidate_to_response(c, i, image_url_by_id)
        for i, c in enumerate(candidates)
    ]


# ---------- POST /recommendations ----------

@router.post(
    "",
    response_model=RecommendationResponse,
    tags=["recommendation"],
)
def post_recommend(
    payload: RecommendationRequest,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    """Top-K candidates for the given context.

    1. Resolve defaults (target_date, season, weather band + source).
    2. Persist last-known location (issue 10.2) — best-effort, never
       fails the recommendation.
    3. Delegate to `run_recommendation()` for wardrobe + history +
       pure call.
    4. Add diagnostic flags + envelope and return.
    """
    # --- defaults ---
    target_date = payload.target_date or date_cls.today()
    season = payload.season or _season_for(target_date)
    band, weather_source = _resolve_weather_band(payload)

    # --- persist last-known location (issue 10.2) ---
    # The weather-alert check in 10.2 needs a location; we have no
    # other place to get it. Writing it here (rather than in /me/inbox
    # itself) means the user is the one supplying the coords — the
    # privacy story is "we remember what you told us, not where you
    # actually are right now". The write is best-effort: a DB error
    # here shouldn't fail the whole recommendation.
    if payload.location is not None:
        try:
            current.last_known_lat = payload.location.lat
            current.last_known_lon = payload.location.lon
            db.add(current)
            db.commit()
            db.refresh(current)
        except Exception:  # noqa: BLE001
            db.rollback()

    # --- wardrobe load (for the diagnostic) ---
    rows = list(
        db.scalars(
            select(ClothingItem).where(
                ClothingItem.user_id == current.id,
                ClothingItem.status == "confirmed",
                ClothingItem.deleted_at.is_(None),
            )
        )
    )
    rec_items = [_to_rec_item(r) for r in rows]

    # --- heavy lifting ---
    candidates = run_recommendation(
        current,
        db,
        occasion=payload.occasion,
        band=band,
        season=season,
        target_date=target_date,
        k=payload.k,
    )

    # --- diagnostic + response shaping ---
    insufficient, missing, too_light = _diagnose_wardrobe(rec_items, band)

    return RecommendationResponse(
        candidates=candidates,
        season=season,
        weather_band=band.value,
        weather_source=weather_source,
        occasion=payload.occasion,
        target_date=target_date,
        k=payload.k,
        insufficient_wardrobe=insufficient,
        missing_categories=[c.value for c in missing],
        wardrobe_too_light=too_light,
    )


def _candidate_to_response(
    cand, idx: int, image_url_by_id: Dict[str, str]
) -> RecommendCandidate:
    return RecommendCandidate(
        id=f"cand-{idx}",
        items=[
            RecommendCandidateItem(
                id=it.id,
                name=it.name,
                category=it.category.value,
                color_primary=it.color.primary,
                color_secondary=it.color.secondary,
                seasons=[s for s in it.seasons],
                tags=sorted(it.tags),
                thickness=it.thickness,
                image_url=image_url_by_id.get(it.id, ""),
            )
            for it in cand.items
        ],
        score=cand.score,
        breakdown=dict(cand.breakdown),
    )


# ---------- POST /recommendations/adopt ----------

@router.post(
    "/adopt",
    response_model=AdoptResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["recommendation"],
)
def post_adopt(
    payload: AdoptRequest,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AdoptResponse:
    """Adopt a candidate: create an Outfit + a WearRecord.

    The Outfit is auto-named "推荐于 YYYY-MM-DD" (overridable),
    occasion defaults to "推荐" (overridable), seasons defaults to
    the union of the items' seasons. The WearRecord points at the
    new outfit for `target_date` (default today, must not be future).
    """
    target_date = payload.target_date or date_cls.today()
    if target_date > date_cls.today():
        raise HTTPException(
            status_code=400,
            detail="target_date must not be in the future",
        )

    # --- resolve items ---
    items = list(
        db.scalars(
            select(ClothingItem).where(
                ClothingItem.id.in_(payload.item_ids),
                ClothingItem.user_id == current.id,
                ClothingItem.deleted_at.is_(None),
            )
        )
    )
    found_ids = {i.id for i in items}
    missing = [i for i in payload.item_ids if i not in found_ids]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"unknown or non-owned item_ids: {missing}",
        )
    if not items:
        # Defensive — payload validation already requires ≥ 1 id, so
        # this only fires on a race with deletion.
        raise HTTPException(status_code=400, detail="no items resolved")

    # --- outfit fields ---
    name = payload.name or f"推荐于 {target_date.isoformat()}"
    occasion = payload.occasion or "推荐"
    if payload.seasons is not None:
        if not payload.seasons:
            raise HTTPException(
                status_code=400,
                detail="seasons must be non-empty if provided",
            )
        seasons = list(payload.seasons)
    else:
        union: Set[Season] = set()
        for it in items:
            for s in (it.seasons or []):
                try:
                    union.add(Season(s))
                except ValueError:
                    # Skip unknown stored values — never 500 on legacy
                    # or import-time data.
                    continue
        if not union:
            # Items have no seasons on file — default to the current
            # season so the row satisfies the model's NOT NULL array.
            union = {_season_for(target_date)}
        seasons = sorted(union, key=lambda s: s.value)

    outfit = Outfit(
        id=str(uuid.uuid4()),
        user_id=current.id,
        name=name,
        item_ids=payload.item_ids,
        occasion=occasion,
        seasons=[s.value for s in seasons],
        is_public=False,
    )
    db.add(outfit)

    # --- wear record ---
    record = WearRecord(
        id=str(uuid.uuid4()),
        user_id=current.id,
        outfit_id=outfit.id,
        date=target_date,
    )
    db.add(record)

    db.commit()
    db.refresh(outfit)
    db.refresh(record)

    return AdoptResponse(
        outfit_id=outfit.id,
        wear_record_id=record.id,
        target_date=target_date,
    )


__all__ = [
    "router",
    "run_recommendation",
    "_map_occasion",
    "_season_for",
]
