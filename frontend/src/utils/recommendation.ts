/**
 * Score-breakdown display helpers (issue 08).
 *
 * The pure recommender returns a `breakdown` dict with raw numeric
 * components (color / occasion / novelty / cold_outer) plus a
 * packed `_notes` string for human consumption. This module turns
 * those into UI-ready values:
 *
 *   - `AXES` lists the 4 axes with their min/max range, label, and
 *     "what does this mean" copy. The view renders the same shape
 *     for all 4 axes (label / bar / raw value / explanation), so
 *     driving it from a single table keeps the look consistent.
 *   - `scoreToPercent` clamps the raw score to 0-100 against the
 *     axis's min/max. We don't show 0% for "neutral" scores — a
 *     score of 0 should sit at 50% (the midpoint of the axis
 *     range), so the bar still reads as "average" not "terrible".
 *   - `parseNotes` splits `_notes` (format: `c | o | n | cold`) and
 *     turns each fragment into a one-line Chinese explanation.
 *     The mapping is a translation table — when the pure function
 *     adds a new note token, you add the matching translation
 *     here, not in the view.
 *
 * The values for AXES.min/max match the prototype's scoring ranges
 * in `backend/app/recommendation/recommendation.py`. If the pure
 * function ever changes a range, update it here too — but the
 * breakdown dict's KEYS are the contract, not the magnitudes, so
 * a future tweak to e.g. "novelty recent-penalty" wouldn't break
 * this display.
 */
import type { RecommendCandidate } from "@/stores/recommendation";

export interface ScoreAxis {
  key: "color" | "occasion" | "novelty" | "cold_outer";
  label: string;
  // Display range for the 0-100 progress bar. The raw score
  // `s` maps to `clamp((s - min) / (max - min) * 100, 0, 100)`.
  min: number;
  max: number;
  // Hint copy shown above the bar.
  hint: string;
  // Tailwind bar fill colour. Kept here so all 4 axes use the
  // same palette without the view template repeating itself.
  barClass: string;
}

export const AXES: ScoreAxis[] = [
  {
    key: "color",
    label: "色彩协调",
    min: -25,
    max: 15,
    hint: "整套衣物的主色搭配是否协调",
    barClass: "bg-rose-400",
  },
  {
    key: "occasion",
    label: "场合匹配",
    min: -15,
    max: 15,
    hint: "风格标签是否对应当前场合",
    barClass: "bg-amber-400",
  },
  {
    key: "novelty",
    label: "新颖度",
    min: -40,
    max: 15,
    hint: "是否避开了 7 天内穿过的衣物",
    barClass: "bg-emerald-400",
  },
  {
    key: "cold_outer",
    label: "外套加分",
    min: 0,
    max: 5,
    hint: "冷天是否有外套",
    barClass: "bg-sky-400",
  },
];

/**
 * Map a raw score to a 0-100 percent. The midpoint of [min, max]
 * maps to 50, so a neutral score doesn't read as "terrible".
 */
export function scoreToPercent(raw: number, axis: ScoreAxis): number {
  const range = axis.max - axis.min;
  if (range <= 0) return 50;
  const pct = ((raw - axis.min) / range) * 100;
  return Math.max(0, Math.min(100, pct));
}

// ---------- _notes parser ----------

/**
 * Parse the packed `_notes` string from the recommender. The string
 * is `c_note | o_note | n_note | cold_note` (4 fragments, always).
 * Returns a partial map: an axis gets `null` when the note is
 * empty or unrecognised — the view falls back to a generic copy.
 */
export function parseNotes(notes: string | undefined): Record<string, string | null> {
  const out: Record<string, string | null> = {
    color: null,
    occasion: null,
    novelty: null,
    cold_outer: null,
  };
  if (!notes) return out;
  const parts = notes.split("|").map((p) => p.trim());
  if (parts.length < 1) return out;
  out.color = explainColor(parts[0] ?? "");
  out.occasion = explainOccasion(parts[1] ?? "");
  out.novelty = explainNovelty(parts[2] ?? "");
  out.cold_outer = explainColdOuter(parts[3] ?? "");
  return out;
}

// Each explain* function translates one of the raw note tokens
// from `score_color_harmony` / `score_occasion_fit` / `score_novelty`
// / the cold-bonus block in `score_outfit`. The token vocabulary
// comes from `backend/app/recommendation/recommendation.py`.

function explainColor(note: string): string | null {
  if (!note) return null;
  if (note === "all-neutral") return "全部中性色,搭配安全。";
  if (note === "one-vivid-on-neutral") return "一个主色 + 多个中性色,经典搭配。";
  if (note === "same-vivid-family") return "同色系不同深浅,呼应得当。";
  if (note === "no-colors") return "无色彩信息,无法评估。";
  if (note.startsWith("clash:")) {
    const colors = note.slice("clash:".length);
    return `主色冲突(${colors}),搭配略显突兀。`;
  }
  return null;
}

function explainOccasion(note: string): string | null {
  if (!note) return null;
  if (note === "no-tags") return "无风格标签,场合匹配默认中性。";
  if (note === "no-style-tags") return "无风格标签,场合匹配默认中性。";
  if (note === "no-tags-for-formal-occasion") {
    return "无风格标签,对正式场合略不匹配。";
  }
  if (note.startsWith("tag-match:")) {
    const tags = note.slice("tag-match:".length);
    return `风格标签匹配(${tags}),适合当前场合。`;
  }
  if (note.startsWith("tag-mismatch:")) {
    const tags = note.slice("tag-mismatch:".length);
    return `风格不匹配(${tags}),与当前场合不符。`;
  }
  return null;
}

function explainNovelty(note: string): string | null {
  if (!note) return null;
  if (note === "no-history") return "没有穿着历史,全部按全新计。";
  // Format from `score_novelty`: "unseen=N older=N recent=N"
  const unseen = /unseen=(\d+)/.exec(note);
  const older = /older=(\d+)/.exec(note);
  const recent = /recent=(\d+)/.exec(note);
  if (!unseen && !older && !recent) return null;
  const u = unseen ? Number(unseen[1]) : 0;
  const o = older ? Number(older[1]) : 0;
  const r = recent ? Number(recent[1]) : 0;
  const parts: string[] = [];
  if (u) parts.push(`${u} 件全新`);
  if (o) parts.push(`${o} 件 30 天内没穿过`);
  if (r) parts.push(`${r} 件 7 天内刚穿过`);
  if (parts.length === 0) return "穿着历史已平衡。";
  return parts.join(" + ") + "。";
}

function explainColdOuter(note: string): string | null {
  if (!note) return null;
  if (note === "outer-in-cold") return "冷天穿上了外套,保暖到位。";
  if (note === "no-outer-bonus") return "冷天未穿外套,无额外加分。";
  return null;
}

// ---------- total sanity ----------

/**
 * Sum the 4 axis values. The view renders this as the "big number"
 * at the top, but only after the recommender already computed it
 * (the `score` field on the candidate). This is exposed so the
 * view can show a "(raw total: 5.0)" tooltip when it differs from
 * the candidate's own `score` (e.g. if the pure function ever adds
 * a 5th axis).
 */
export function sumBreakdown(c: RecommendCandidate): number {
  return AXES.reduce((acc, ax) => acc + (Number(c.breakdown[ax.key]) || 0), 0);
}
