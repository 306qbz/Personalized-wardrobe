"""Unit tests for the pure recommendation module (issue 07).

These tests are intentionally pure: no DB, no HTTP, no FastAPI. The
recommend() function is a deterministic pure function over its
arguments — if any of these tests touch I/O we have leaked an
implementation detail into the contract and the test is wrong.

The orchestrator tests live in `test_orchestrator.py` (HTTP-level) and
the E2E tests live in `e2e/recommendation.spec.ts`. This file is the
smallest possible seam that proves the lifted-from-prototype logic
behaves correctly.
"""
from datetime import date

import pytest

from app.recommendation import (
    Category,
    Color,
    Occasion,
    RecommendContext,
    Season,
    WeatherBand,
    WeatherContext,
    WearRecord,
)
from app.recommendation import ClothingItem as RecClothingItem
from app.recommendation.recommendation import (
    filter_by_season,
    filter_by_thickness,
    generate_candidates,
    group_by_category,
    recommend,
    score_color_harmony,
    score_novelty,
    score_occasion_fit,
    score_outfit,
)


# ---------- fixtures ----------

def item(
    id: str,
    *,
    category: Category = Category.TOP,
    color: str = "白",
    secondary: str | None = None,
    seasons: set[Season] | None = None,
    tags: set[str] | None = None,
    thickness: int = 2,
) -> RecClothingItem:
    return RecClothingItem(
        id=id,
        name=id,
        category=category,
        color=Color(primary=color, secondary=secondary),
        seasons=seasons if seasons is not None else {Season.SPRING, Season.SUMMER},
        tags=tags or set(),
        thickness=thickness,
    )


def ctx(
    *,
    season: Season = Season.SPRING,
    band: WeatherBand = WeatherBand.MILD,
    occasion: Occasion = Occasion.CASUAL,
    target_date: date = date(2026, 4, 1),
) -> RecommendContext:
    return RecommendContext(
        weather=WeatherContext(band=band),
        occasion=occasion,
        season=season,
        target_date=target_date,
    )


# ---------- filter_by_season ----------

class TestFilterBySeason:
    def test_item_matches_any_of_its_seasons(self):
        t = item("t", seasons={Season.SPRING, Season.SUMMER})
        assert filter_by_season([t], Season.SPRING) == [t]
        assert filter_by_season([t], Season.SUMMER) == [t]

    def test_item_excluded_when_season_not_listed(self):
        t = item("t", seasons={Season.SUMMER})
        assert filter_by_season([t], Season.WINTER) == []

    def test_empty_wardrobe_returns_empty(self):
        assert filter_by_season([], Season.SPRING) == []


# ---------- filter_by_thickness ----------

class TestFilterByThickness:
    def test_inner_layer_must_meet_band_floor(self):
        thin = item("thin", category=Category.TOP, thickness=1)
        thick = item("thick", category=Category.TOP, thickness=3)
        # HOT band floor is 1 — both pass (1 >= 1, 3 >= 1).
        assert filter_by_thickness([thin, thick], WeatherBand.HOT) == [thin, thick]
        # FREEZING band floor is 3 — thin must drop.
        assert filter_by_thickness([thin, thick], WeatherBand.FREEZING) == [thick]

    def test_outer_required_in_cold_but_thickness_ge_2(self):
        thin_outer = item("o1", category=Category.OUTER, thickness=1)
        thick_outer = item("o2", category=Category.OUTER, thickness=3)
        # In cold, an outer thickness-1 should drop.
        out = filter_by_thickness([thin_outer, thick_outer], WeatherBand.COLD)
        assert thin_outer not in out
        assert thick_outer in out

    def test_outer_optional_in_warm_bands(self):
        thin_outer = item("o1", category=Category.OUTER, thickness=1)
        # In HOT, the outer is allowed (people skip it; we don't pre-suppress).
        assert thin_outer in filter_by_thickness([thin_outer], WeatherBand.HOT)
        # In WARM, the outer is also allowed.
        assert thin_outer in filter_by_thickness([thin_outer], WeatherBand.WARM)


# ---------- score_color_harmony ----------

class TestColorHarmony:
    def test_all_neutral_is_mildly_rewarded(self):
        items = [item("t", color="白"), item("b", category=Category.BOTTOM, color="黑")]
        score, note = score_color_harmony(items)
        assert score == pytest.approx(8.0)
        assert note == "all-neutral"

    def test_one_vivid_on_neutral_is_highest(self):
        items = [
            item("t", color="白"),
            item("b", category=Category.BOTTOM, color="红"),
        ]
        score, note = score_color_harmony(items)
        assert score == pytest.approx(15.0)
        assert note == "one-vivid-on-neutral"

    def test_two_vivids_same_family_ok(self):
        # "深红" and "浅红" both strip the variant suffix to "红" — same family.
        items = [
            item("t", color="深红"),
            item("b", category=Category.BOTTOM, color="浅红"),
        ]
        score, note = score_color_harmony(items)
        assert score == pytest.approx(6.0)
        assert note == "same-vivid-family"

    def test_two_distinct_vivids_clash(self):
        items = [
            item("t", color="红"),
            item("b", category=Category.BOTTOM, color="绿"),
        ]
        score, note = score_color_harmony(items)
        assert score == pytest.approx(-25.0)
        assert note.startswith("clash:")

    def test_secondary_color_counts(self):
        # secondary is bold red, primary is white — still one-vivid-on-neutral.
        items = [
            item("t", color="白", secondary="红"),
            item("b", category=Category.BOTTOM, color="黑"),
        ]
        score, note = score_color_harmony(items)
        assert score == pytest.approx(15.0)


# ---------- score_occasion_fit ----------

class TestOccasionFit:
    def test_tag_match_for_work(self):
        items = [item("t", tags={"商务"})]
        score, note = score_occasion_fit(items, Occasion.WORK)
        assert score == pytest.approx(12.0)
        assert note.startswith("tag-match:")

    def test_mismatch_penalises(self):
        items = [item("t", tags={"甜美"})]
        score, note = score_occasion_fit(items, Occasion.WORK)
        assert score == pytest.approx(-8.0)
        assert note.startswith("tag-mismatch:")

    def test_no_tags_for_formal_occasion_penalises(self):
        items = [item("t", tags=set())]
        score, note = score_occasion_fit(items, Occasion.FORMAL)
        assert score == pytest.approx(-5.0)

    def test_no_tags_for_casual_is_neutral(self):
        items = [item("t", tags=set())]
        score, note = score_occasion_fit(items, Occasion.CASUAL)
        assert score == pytest.approx(0.0)


# ---------- score_novelty ----------

class TestNovelty:
    def test_empty_history_rewards_everything(self):
        items = [item("a"), item("b")]
        score, _ = score_novelty(items, [], date(2026, 4, 1))
        assert score > 0  # no-history bonus

    def test_recently_worn_penalised(self):
        items = [item("a"), item("b")]
        # a was worn 2 days ago — in the 7-day "recent" window.
        history = [WearRecord(date=date(2026, 3, 30), item_ids={"a"})]
        score, note = score_novelty(items, history, date(2026, 4, 1))
        assert "recent=1" in note
        # recent penalty (-8) outweighs the unseen (+3) on b → score negative.
        assert score < 0

    def test_older_worn_rewards(self):
        items = [item("a")]
        # a was worn 60 days ago — outside the 30-day reward window? Actually
        # the 30-day "older" check uses `last_worn < today - 30`, so 60 days
        # ago qualifies.
        history = [WearRecord(date=date(2026, 2, 1), item_ids={"a"})]
        score, note = score_novelty(items, history, date(2026, 4, 1))
        assert "older=1" in note
        assert score == pytest.approx(2.0)

    def test_unseen_rewards(self):
        items = [item("a")]
        history: list[WearRecord] = []
        score, note = score_novelty(items, history, date(2026, 4, 1))
        assert "unseen=1" in note
        assert score == pytest.approx(3.0)

    def test_mixed_signals(self):
        items = [item("a"), item("b"), item("c")]
        history = [
            # a: worn 2 days ago (recent, -8)
            WearRecord(date=date(2026, 3, 30), item_ids={"a"}),
            # b: worn 60 days ago (older, +2)
            WearRecord(date=date(2026, 2, 1), item_ids={"b"}),
            # c: never worn (unseen, +3)
        ]
        score, note = score_novelty(items, history, date(2026, 4, 1))
        # -8 + 2 + 3 = -3
        assert score == pytest.approx(-3.0)
        assert "recent=1" in note
        assert "older=1" in note
        assert "unseen=1" in note


# ---------- generate_candidates ----------

class TestGenerateCandidates:
    def _full_wardrobe(self) -> dict[Category, list[RecClothingItem]]:
        return {
            Category.TOP: [item("t1"), item("t2")],
            Category.BOTTOM: [item("b1")],
            Category.SHOE: [item("s1")],
            Category.OUTER: [item("o1")],
            Category.BAG: [item("bag1")],
            Category.ACCESSORY: [item("a1")],
        }

    def test_full_wardrobe_generates_combos(self):
        groups = self._full_wardrobe()
        candidates = generate_candidates(groups)
        # required combos: 2*1*1 = 2 (t1/t2 × b1 × s1)
        # optional combos: (skip/o1) × (skip/bag1) × (skip/a1) = 2*2*2 = 8
        # total = 16
        assert len(candidates) == 16

    def test_empty_required_category_returns_no_candidates(self):
        groups = {
            Category.TOP: [item("t1")],
            Category.BOTTOM: [],  # missing!
            Category.SHOE: [item("s1")],
        }
        assert generate_candidates(groups) == []

    def test_optional_empty_means_only_skip_option(self):
        groups = {
            Category.TOP: [item("t1")],
            Category.BOTTOM: [item("b1")],
            Category.SHOE: [item("s1")],
            Category.OUTER: [],
            Category.BAG: [],
            Category.ACCESSORY: [],
        }
        # No optionals to choose → 1 candidate with required only.
        assert len(generate_candidates(groups)) == 1


# ---------- recommend (integration of the above) ----------

class TestRecommend:
    def test_empty_wardrobe_returns_empty(self):
        out = recommend([], ctx(), [], k=5)
        assert out == []

    def test_top_k_respects_k(self):
        # Build 8 distinct top+bottom+shoe combos via 2 tops, 2 bottoms, 2 shoes.
        wardrobe = [
            item(f"t{i}", category=Category.TOP) for i in range(2)
        ] + [
            item(f"b{i}", category=Category.BOTTOM) for i in range(2)
        ] + [
            item(f"s{i}", category=Category.SHOE) for i in range(2)
        ]
        out = recommend(wardrobe, ctx(), [], k=3)
        assert len(out) == 3
        # Sorted by score desc.
        scores = [o.score for o in out]
        assert scores == sorted(scores, reverse=True)

    def test_season_filter_drops_offseason_items(self):
        wardrobe = [
            item("winter_top", category=Category.TOP, seasons={Season.WINTER}),
            item("spring_top", category=Category.TOP, seasons={Season.SPRING}),
            item("b", category=Category.BOTTOM, seasons={Season.SPRING}),
            item("s", category=Category.SHOE, seasons={Season.SPRING}),
        ]
        out = recommend(wardrobe, ctx(season=Season.SPRING), [], k=5)
        # winter_top has no SPRING in its seasons — must be absent.
        assert all(c.items[0].id != "winter_top" for c in out)
        # All candidates must use a top with SPRING in its seasons.
        assert all(Season.SPRING in c.items[0].seasons for c in out)
        # The only top still eligible is spring_top, so every candidate
        # uses it.
        assert all(c.items[0].id == "spring_top" for c in out)

    def test_cold_band_drops_thin_inner_layers(self):
        # FREEZING requires inner thickness >= 3. The T-shirt (1) must
        # drop, the coat (3) must stay. Bottoms/shoes also need >= 3
        # so the candidate space isn't empty.
        all_seasons = {Season.SPRING, Season.SUMMER, Season.AUTUMN, Season.WINTER}
        wardrobe = [
            item("tshirt", category=Category.TOP, thickness=1, seasons=all_seasons),
            item("coat", category=Category.TOP, thickness=3, seasons=all_seasons),
            item("b", category=Category.BOTTOM, thickness=3, seasons=all_seasons),
            item("s", category=Category.SHOE, thickness=3, seasons=all_seasons),
        ]
        out = recommend(wardrobe, ctx(band=WeatherBand.FREEZING), [], k=5)
        assert len(out) == 1  # only one viable combo
        tops = [i for i in out[0].items if i.category == Category.TOP]
        assert all(t.id == "coat" for t in tops)

    def test_recently_worn_item_suppressed(self):
        today = date(2026, 4, 1)
        wardrobe = [
            item("fresh", category=Category.TOP),
            item("stale", category=Category.TOP),
            item("b", category=Category.BOTTOM),
            item("s", category=Category.SHOE),
        ]
        history = [
            # `stale` was worn 2 days ago — strong penalty.
            WearRecord(date=today.replace(day=today.day - 2), item_ids={"stale"}),
        ]
        # k=1 so we assert the *top* pick, not that the loser disappears
        # (candidates outside the budget can still surface; the 7-day
        # window only nudges ordering).
        out = recommend(wardrobe, ctx(target_date=today), history, k=1)
        assert len(out) == 1
        top_tops = [i for i in out[0].items if i.category == Category.TOP]
        assert top_tops[0].id == "fresh"

    def test_cold_outer_bonus(self):
        # With COLD band, a candidate with an OUTER should outrank one without,
        # all else equal.
        winter_set = {
            Season.WINTER,
            Season.AUTUMN,
            Season.SPRING,
            Season.SUMMER,
        }
        wardrobe = [
            item("t", category=Category.TOP, seasons=winter_set, thickness=3),
            item("b", category=Category.BOTTOM, seasons=winter_set, thickness=3),
            item("s", category=Category.SHOE, seasons=winter_set, thickness=3),
            item("o", category=Category.OUTER, seasons=winter_set, thickness=3),
        ]
        out = recommend(wardrobe, ctx(band=WeatherBand.COLD), [], k=5)
        # The top candidate should include the outer.
        assert any(i.id == "o" for i in out[0].items)
        # `breakdown` should mention the cold_outer bonus.
        assert "cold_outer" in out[0].breakdown

    def test_tie_break_is_deterministic(self):
        # Two identical candidates (different item ids) — order is stable
        # across repeated calls.
        wardrobe = [
            item("t1", category=Category.TOP),
            item("t2", category=Category.TOP),
            item("b", category=Category.BOTTOM),
            item("s", category=Category.SHOE),
        ]
        first = [o.items[0].id for o in recommend(wardrobe, ctx(), [], k=5)]
        for _ in range(5):
            again = [o.items[0].id for o in recommend(wardrobe, ctx(), [], k=5)]
            assert first == again

    def test_returns_at_most_k(self):
        # Big wardrobe, small k.
        wardrobe = (
            [item(f"t{i}", category=Category.TOP) for i in range(4)]
            + [item("b", category=Category.BOTTOM)]
            + [item("s", category=Category.SHOE)]
        )
        out = recommend(wardrobe, ctx(), [], k=2)
        assert len(out) <= 2

    def test_score_outfit_returns_breakdown(self):
        wardrobe = [item("t"), item("b", category=Category.BOTTOM), item("s", category=Category.SHOE)]
        c = score_outfit(wardrobe, ctx(), [])
        assert {"color", "occasion", "novelty", "cold_outer", "_notes"} <= set(c.breakdown.keys())


# ---------- ADR-0003: season must be explicit on the context ----------

class TestADR0003:
    def test_recommend_context_requires_season_field(self):
        # ADR-0003: season is explicit on the context — the recommender
        # must never infer it. The dataclass has no default for `season`,
        # so omitting it raises TypeError. If anyone ever loosens the
        # contract (e.g. by adding `season: Season = Season.SPRING`),
        # this test fails immediately.
        with pytest.raises(TypeError):
            RecommendContext(  # type: ignore[call-arg]
                weather=WeatherContext(band=WeatherBand.MILD),
                occasion=Occasion.CASUAL,
                target_date=date(2026, 4, 1),
            )
