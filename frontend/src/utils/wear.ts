/**
 * Wear-stat utilities (issue 11.3).
 *
 * The wardrobe / outfit detail pages both render "上次穿:N 天前" next to
 * a (separately-fetched) wear record count. We share the formatting +
 * "is this a long-unworn amber row?" predicate so the two views stay
 * consistent.
 *
 * `LONG_UNWORN_DAYS` is the threshold for the amber highlight. 30 days
 * matches the spec; bumping it later is a single-line change here.
 */

/** Inclusive threshold (in days) above which the UI surfaces an amber
 *  "久未穿" highlight. Mirrors the 11.3 acceptance criterion. */
export const LONG_UNWORN_DAYS = 30;

/** Whole-day difference between `iso` and today. `null` for `iso =
 *  null` (item never worn). Both ends are interpreted in the user's
 *  local timezone — the ISO strings are wall-clock dates, not
 *  timestamps, so there's no tz drift. */
export function daysSince(iso: string | null | undefined, now: Date = new Date()): number | null {
  if (!iso) return null;
  // Strip to the date portion so a stray time component can't shift the day.
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return null;
  const a = Date.UTC(y, m - 1, d);
  const b = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.max(0, Math.round((b - a) / 86_400_000));
}

/** "今天 / 昨天 / N 天前" — the Chinese label rendered next to the
 *  count. Falls back to "从未穿过" when `iso` is null. */
export function formatLastWorn(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "从未穿过";
  const days = daysSince(iso, now);
  if (days === null) return "从未穿过";
  if (days === 0) return "今天";
  if (days === 1) return "昨天";
  return `${days} 天前`;
}

/** True when the item / outfit hasn't been worn for strictly more
 *  than `LONG_UNWORN_DAYS` days. Matches the 11.3 spec (`>30 天`).
 *  Never-worn items are NOT amber — the user just added them; the
 *  highlight would be a false alarm. */
export function isLongUnworn(iso: string | null | undefined, now: Date = new Date()): boolean {
  const days = daysSince(iso, now);
  if (days === null) return false;
  return days > LONG_UNWORN_DAYS;
}

/** Coarse relative-time label for an arbitrary past ISO date — used
 *  by the plaza (issue 13.2) to render "公开于 N 天前" / "3 周前" /
 *  the YYYY-MM-DD fallback for older rows. Sibling of `formatLastWorn`
 *  (which only ever means "last worn"); `formatRelativeFromNow` is
 *  the general "how long ago was this timestamp" formatter.
 *
 *  Buckets (matches the 13.2 spec):
 *    days < 1  → "今天"
 *    days < 2  → "昨天"
 *    days < 7  → "N 天前"
 *    days < 30 → "N 周前"
 *    else      → "YYYY-MM-DD"
 *
 *  Both ends are interpreted in the user's local timezone (the ISO
 *  strings are wall-clock dates, not timestamps, so there's no tz
 *  drift). Null / unparseable inputs fall back to the date portion
 *  of the input — never throw. */
export function formatRelativeFromNow(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "";
  const days = daysSince(iso, now);
  if (days === null) return iso.slice(0, 10);
  if (days === 0) return "今天";
  if (days === 1) return "昨天";
  if (days < 7) return `${days} 天前`;
  if (days < 30) {
    const weeks = Math.floor(days / 7);
    return `${weeks} 周前`;
  }
  return iso.slice(0, 10);
}