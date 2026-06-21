# 衣物录入流程 — UI prototype

**Status:** throwaway. Delete or absorb when the question is answered.

## Question

What should the "user just took a photo of a new clothing item" screen
look like? Three radically different layouts for the same step, side by
side, so the user can flip between them and pick (or steal bits).

## Variants

- **A — Photo-First** — big photo, CV results as compact amber chips
  below, single "确认录入" CTA. Trust the photo, hide the fields.
- **B — Stepped Form** — explicit 3-step wizard, every field visible
  and editable on this step, small thumbnail in the corner. Teach the
  user where they are.
- **C — AI-First** — photo smaller, each field is a row with a huge
  CV guess + ✓/✎ toggle. Default to accept; only expand a field if
  the user pushes back.

All three share the same mock CV output (`data.js`), so differences are
purely layout/affordance, not data.

## Run

From the repo root:

```
python -m http.server 8000 --directory prototype/wardrobe-input
```

Then open `http://localhost:8000/` in a browser. You'll land on
variant A. Use the floating bottom bar (or `←` / `→` arrow keys) to
cycle through B and C.

## Files

- `data.js` — shared mock photo + CV guess
- `switcher.js` — floating variant switcher
- `index.html` — redirect to A
- `variant-a.html` / `variant-b.html` / `variant-c.html`

## What to watch for

- Does A feel too "trusting" — i.e. is the user worried they missed
  something? If so, the photo dominates too much.
- Does B feel tedious on the **second** item (i.e. once the user
  has seen the form once, do they want a faster path)?
- Does C feel "magical" or "scary" — i.e. is auto-accepting 4
  fields at once a relief or a worry?
- When you switch variants, does the photo thumbnail stay the same
  (it should — `data.js` is shared). If you wanted to A/B test CV
  quality, that's a different prototype.

## After the session

Write the verdict in `NOTES.md` (which variant won, which pieces
to steal from losers, and whether the chosen layout needs a
follow-up variant). Then delete this folder, or fold the winner
into the real codebase.
