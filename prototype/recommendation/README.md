# Recommendation prototype

**Status:** throwaway. Delete or absorb when the question is answered.

## Question being answered

Does the recommendation logic feel right when driven by hand? Specifically:

1. Does season + thickness filtering leave a sensible candidate pool for the
   current weather band?
2. Does the candidate generator produce complete outfits (top + bottom + shoe
   required; outer / bag / accessory optional) without combinatorial blow-up?
3. Does the scoring function — color harmony, occasion fit, novelty, cold-outer
   bonus — surface meaningfully different recommendations across contexts?
4. Does the wear history actually shift rankings (avoid-recent + reward-forgotten)?

## Shape

A pure module (`recommendation.py`) with a small set of pure functions over
the domain types in `model.py`. No I/O, no terminal code. The TUI
(`tui.py`) is a thin shell that drives it.

When the design stabilises, lift the module into the real codebase; delete
the TUI.

## Run

From the repo root:

```
python prototype/recommendation/tui.py
```

Requires Python 3.10+ (uses `set[str]` annotations). No third-party deps.

## Keys

- `w` — cycle weather (严寒 → 冷 → 适中 → 暖 → 热)
- `o` — cycle occasion (上班 → 休闲 → 正式 → 运动 → 约会)
- `g` — generate top-5 recommendations
- `1`-`5` — select a candidate to inspect its score breakdown
- `a` — mark the selected candidate as "wore it on the target date" (adds a WearRecord)
- `r` — reset wardrobe and history to the demo
- `q` — quit

## What to watch for

- When you switch from `MILD 15°C` to `HOT 32°C`, do the tops and bottoms
  shift to thickness=1 items? Does the outer disappear? If an unsuitable
  item keeps winning, the thickness filter is wrong.
- When you switch occasion from `WORK` to `SPORT`, do the formal items
  (黑西裤, 黑色西装外套) drop down? If they keep winning, the occasion
  scoring is too weak.
- After pressing `a` to mark a winner as worn, generating again — do the
  same items get penalised? This is the novelty scoring in action.
- The demo has `T06` (米色毛衣) marked as worn yesterday. Generating for
  winter WORK should still prefer other items first; if `T06` keeps
  surfacing as the top pick, novelty is broken.

## After the session

Fill in `NOTES.md` with what the prototype taught you (and what it didn't).
That's the only thing worth keeping from this folder.
