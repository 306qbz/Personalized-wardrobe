# Recommendation prototype — initial findings

Captured while building the prototype (before user-driven exploration).

## What the prototype exposed (so far)

1. **Season must be explicit, not derived from target_date.** Initial design
   derived season from `target_date.month`. That broke "what should I wear
   in Chengdu on a freezing June day" — the user is in SUMMER wardrobe but
   the weather is FREEZING. Fix: `RecommendContext.season` is now an explicit
   field. Worth a follow-up ADR ("season is orthogonal to weather band").
2. **`filter_by_thickness` is asymmetric across categories.** Outerwear
   needs the band to be a floor for thickness in cold/frozen (no T-shirt
   outer), but inners shouldn't be capped at the band upper bound (a thick
   knit on a 22°C day is fine, but a thin outer on a 5°C day is not). The
   current rule splits inner vs outer.
3. **Combinatorial explosion is real but bounded.** With ~25 items, top
   × bottom × shoe × (outer + bag + accessory as independent slots) is
   ~6×6×4×5×3×3 ≈ 6480 candidates. Sortable in <100ms in-memory. No
   need for smarter enumeration yet.
4. **Demo wardrobe must include thickness-3 bottoms and shoes** to test
   freezing-weather recommendations. Without `B06: 加厚羊毛裤` and
   `S05: 雪地靴`, FREEZING + required-categories has 0 candidates.
   This is a real product data question: do we force users to "complete"
   their wardrobe before unlocking cold-weather recs, or recommend with
   what they have and degrade gracefully?
5. **Novelty scoring can't outvote "the only viable item".** T06 (米色毛衣)
   is the only WINTER + thickness-3 top, so it wins for WINTER DATE
   even though demo history marks it as worn yesterday. With a real
   wardrobe, novelty will have more signal; for a thin demo, it's
   masked. Watch this in real tests.

## What still needs driving (for the user)

- Manually cycle through all weather/occasion/season combos and watch
  the breakdowns — do scores feel meaningful, or are weights off?
- Press `a` after selecting a winner, regenerate, and check that
  recent-wear penalties shift the ranking.
- Edge case: what happens if a category is empty (e.g. user has no
  bags)? Currently `optional_per_category[c] = [[]]` for empty groups,
  which produces the "no bag" candidate — verify that path.
- Edge case: very thin wardrobe (delete some items by hand-editing
  `demo_data.py`). How does it degrade?

## To lift into the real codebase

- `model.py` types map cleanly to domain glossary — keep.
- `recommendation.py` functions are pure and small — keep.
- `score_*` weights (15 / 12 / 5 / -8 / -25 etc.) are guesses, not
  measurements. After user testing, capture actual numbers.
- `tui.py` — delete.
