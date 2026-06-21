/**
 * WearRecord Pinia store: mark a wear, list history, derive the
 * "最近穿过" set for the wardrobe badge (issue 06), and the
 * month-aggregated calendar (issue 11.1 + 11.2).
 *
 * The wardrobe view shows a "最近穿过" overlay on any ClothingItem whose
 * id appears in a wear record from the last 7 days. We don't keep a
 * separate ref for that — it's derived from the same `records` list the
 * history view renders, filtered to a 7-day window. Trade-off: the
 * wardrobe view's call to `fetchRecent()` is what populates the badge,
 * so navigating back from the history view doesn't blow it away (the
 * history view's fetch is a superset of the recent 7 days).
 *
 * The calendar lives in its own ref (`calendar`) so a refresh of the
 * month view doesn't disturb the list-view state, and vice versa.
 */
import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { api, refreshCsrf } from "@/api/client";
import type { Season } from "@/stores/wardrobe";

// Re-export Season so views can `import type { Season } from
// "@/stores/wear"` without bouncing through `@/stores/wardrobe`. The
// underlying type lives in wardrobe because that's the canonical
// home for the ClothingItem enum import, but wear's API surface
// (WearRecord.outfit_seasons etc.) also needs it.
// Fix for issue 12.3's handoff call-out — pre-existing TS2459 in
// SaveAsOutfitModal.vue + WearHistoryView.vue that this resolved.
export type { Season } from "@/stores/wardrobe";

export interface WearRecord {
  id: string;
  outfit_id: string;
  date: string;  // ISO yyyy-mm-dd
  created_at: string;
  // Resolved outfit fields (set by the server; placeholders if the
  // outfit is soft-deleted).
  outfit_name: string;
  outfit_item_ids: string[];
  outfit_item_deleted: boolean[];
  // Issue 11.4: source outfit's occasion (string, freeform — typed
  // by the user originally). Empty when the source is soft-deleted.
  // The "保存为搭配" modal uses this as the default occasion chip.
  outfit_occasion: string;
  // Issue 11.4: source outfit's seasons. Empty array when the source
  // outfit is soft-deleted. The "保存为搭配" modal uses this to
  // pre-fill its season chips.
  outfit_seasons: Season[];
}

export interface CreateWearInput {
  outfit_id: string;
  date: string;  // yyyy-mm-dd
}

/** One day cell in the calendar response (issue 11.1). `records`
 *  is empty when the day has no wear records. */
export interface CalendarDay {
  date: string;
  records: WearRecord[];
}

/** Month-aggregated calendar response. `month` echoes the requested
 *  month in canonical YYYY-MM form; `days` always has one entry per
 *  day in the month, sorted ascending. */
export interface CalendarMonth {
  month: string;
  days: CalendarDay[];
}

const RECENT_WINDOW_DAYS = 7;

function toISODate(d: Date): string {
  // Local-date → "YYYY-MM-DD" (no UTC shift; matches what <input type=date>
  // emits and what the user sees on the wall clock).
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export const useWearStore = defineStore("wear", () => {
  const records = ref<WearRecord[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);

  // Calendar state (issue 11.1 + 11.2). `calendar` is the most-recently
  // fetched month (used by the month grid view); `loadingCalendar` is
  // separate from `loading` so list / month can refresh independently.
  const calendar = ref<CalendarMonth | null>(null);
  const loadingCalendar = ref(false);

  /** Ids of items referenced by any wear record in the last
   *  `RECENT_WINDOW_DAYS` days. Used by the wardrobe view to render
   *  the "最近穿过" badge. */
  const recentlyWornItemIds = computed<Set<string>>(() => {
    const cutoff = new Date();
    cutoff.setDate(cutoff.getDate() - (RECENT_WINDOW_DAYS - 1));
    cutoff.setHours(0, 0, 0, 0);
    const cutoffISO = toISODate(cutoff);
    const out = new Set<string>();
    for (const r of records.value) {
      if (r.date >= cutoffISO) {
        for (let i = 0; i < r.outfit_item_ids.length; i++) {
          // Skip soft-deleted items — the row is still here so historical
          // wear stays accurate, but the wardrobe shouldn't badge a
          // deleted item.
          if (!r.outfit_item_deleted[i]) {
            out.add(r.outfit_item_ids[i]);
          }
        }
      }
    }
    return out;
  });

  /** Fetch the last 7 days of wear records. Used by the wardrobe view
   *  on mount. */
  async function fetchRecent(): Promise<void> {
    const today = new Date();
    const from = new Date(today);
    from.setDate(from.getDate() - (RECENT_WINDOW_DAYS - 1));
    await fetchHistory({ from: toISODate(from), to: toISODate(today) });
  }

  /** Fetch records in [from, to] inclusive. Default = last 30 days. */
  async function fetchHistory(opts?: { from?: string; to?: string }): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const params: Record<string, string> = {};
      if (opts?.from) params.from = opts.from;
      if (opts?.to) params.to = opts.to;
      const res = await api.get<{ items: WearRecord[]; total: number }>(
        "/wear-records",
        { params },
      );
      records.value = res.data.items;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载穿着历史失败";
      records.value = [];
    } finally {
      loading.value = false;
    }
  }

  /** Fetch a month's calendar aggregation (issue 11.1). Empty days
   *  are included in the response — the frontend's grid never fills
   *  gaps itself. */
  async function fetchCalendar(month?: string): Promise<void> {
    loadingCalendar.value = true;
    error.value = null;
    try {
      const params: Record<string, string> = {};
      if (month) params.month = month;
      const res = await api.get<CalendarMonth>("/wear-records/calendar", { params });
      calendar.value = res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载日历失败";
      calendar.value = null;
    } finally {
      loadingCalendar.value = false;
    }
  }

  async function markWear(input: CreateWearInput): Promise<WearRecord | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<WearRecord>("/wear-records", input);
      // Prepend so the new record shows at the top of the history list
      // without a refetch.
      records.value = [res.data, ...records.value];
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "标记穿着失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  return {
    records,
    loading,
    error,
    calendar,
    loadingCalendar,
    recentlyWornItemIds,
    fetchRecent,
    fetchHistory,
    fetchCalendar,
    markWear,
  };
});
