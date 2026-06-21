/**
 * Plaza Pinia store (issue 13.2, sort option added in 15.2).
 *
 * Browse + copy public outfits from other users. The backend schema is
 * privacy-first (no `user_id` / `created_by` in any of the response
 * models — see `app/schemas/plaza.py`); the store mirrors that — we
 * never look up or display the outfit's author.
 *
 * Sort modes (issue 15.2):
 *   - `recent` (default): `published_at DESC` — what 13.2 shipped.
 *   - `popular`: 7-UTC-day window copy-count DESC with `published_at
 *     DESC` tiebreak. Outfits with 0 copies in the window still
 *     appear, sorted to the bottom. Backed by
 *     `OutfitCopy.ix_outfit_copies_source_time` on the backend.
 *     The sort is **session-scoped** (the store's `sort` ref is
 *     reset on every page navigation; we deliberately don't
 *     persist it to the URL or localStorage — a fresh visit
 *     lands on `recent`, matching the spec's "默认按时间倒序"
 *     line).
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { api, refreshCsrf } from "@/api/client";
import { useWardrobeStore, type Season } from "@/stores/wardrobe";

export interface PlazaItem {
  id: string;
  name: string | null;
  category: string; // ClothingCategory enum string
  color_primary: string;
  color_secondary: string | null;
  image_url: string;
}

export interface PlazaOutfitSummary {
  id: string;
  name: string;
  occasion: string;
  seasons: Season[];
  item_count: number;
  thumbnails: PlazaItem[];
  has_more_items: boolean;
  published_at: string; // ISO
  copy_count: number;
}

export interface PlazaOutfitDetail {
  id: string;
  name: string;
  occasion: string;
  seasons: Season[];
  items: PlazaItem[];
  published_at: string;
  copy_count: number;
}

export interface PlazaListResponse {
  items: PlazaOutfitSummary[];
  page: number;
  page_size: number;
  total: number;
}

export interface CopyResult {
  source_outfit_id: string;
  new_item_ids: string[];
}

/** Plaza sort modes (issue 15.2). Mirrors the backend
 *  `PLAZA_SORT_RECENT` / `PLAZA_SORT_POPULAR` constants. */
export type PlazaSort = "recent" | "popular";
export const PLAZA_SORT_RECENT: PlazaSort = "recent";
export const PLAZA_SORT_POPULAR: PlazaSort = "popular";

export const usePlazaStore = defineStore("plaza", () => {
  const items = ref<PlazaOutfitSummary[]>([]);
  const total = ref(0);
  const page = ref(1);
  const pageSize = ref(20);
  const loading = ref(false);
  const error = ref<string | null>(null);
  // Active filters. Mutating these + calling `fetchPlazaList()` re-fetches
  // page 1 (the "filter 改 → 重拉第一页" UX from the 13.2 spec). The
  // chips read these refs to render the active state.
  const filters = ref<{ occasion: string | null; season: Season | null }>({
    occasion: null,
    season: null,
  });
  // Active sort mode (issue 15.2). Kept as a separate top-level ref
  // (not nested in `filters`) because sort is a "view mode" rather
  // than a filter — it has no "all" value, and the UI control is a
  // segmented control instead of a chip row. Default `recent` so a
  // fresh visit lands on the 13.2 behaviour.
  const sort = ref<PlazaSort>(PLAZA_SORT_RECENT);

  async function fetchPlazaList(opts?: {
    page?: number;
    pageSize?: number;
    append?: boolean;
  }): Promise<void> {
    const targetPage = opts?.page ?? (opts?.append ? page.value + 1 : 1);
    const targetSize = opts?.pageSize ?? pageSize.value;
    loading.value = true;
    error.value = null;
    try {
      const params: Record<string, string> = {
        page: String(targetPage),
        page_size: String(targetSize),
      };
      if (filters.value.occasion) params.occasion = filters.value.occasion;
      if (filters.value.season) params.season = filters.value.season;
      // Issue 15.2: send `?sort=popular` when active. The default
      // (`recent`) is omitted from the URL so the request shape
      // stays byte-identical to the 13.2 behaviour — easier to
      // regression-test, and the URL doesn't expose a default param.
      if (sort.value !== PLAZA_SORT_RECENT) {
        params.sort = sort.value;
      }
      const res = await api.get<PlazaListResponse>("/plaza", { params });
      if (opts?.append) {
        items.value = [...items.value, ...res.data.items];
      } else {
        items.value = res.data.items;
      }
      total.value = res.data.total;
      page.value = res.data.page;
      pageSize.value = res.data.page_size;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载广场失败";
      if (!opts?.append) {
        items.value = [];
        total.value = 0;
      }
    } finally {
      loading.value = false;
    }
  }

  async function fetchPlazaOutfit(
    id: string,
  ): Promise<PlazaOutfitDetail | null> {
    try {
      const res = await api.get<PlazaOutfitDetail>(`/plaza/${id}`);
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      // 404 ("outfit not public") returns null so the view can render
      // its 404 panel; any other failure still surfaces the detail
      // string in `error`.
      error.value = typeof detail === "string" ? detail : "加载搭配失败";
      return null;
    }
  }

  async function copyPlazaOutfit(id: string): Promise<CopyResult | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<CopyResult>(`/plaza/${id}/copy`);
      // Refresh the caller's confirmed wardrobe so navigating to
      // /wardrobe shows the freshly-copied items immediately.
      const wardrobe = useWardrobeStore();
      await wardrobe.fetchItems({ status: "confirmed" });
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "复制失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  return {
    items,
    total,
    page,
    pageSize,
    loading,
    error,
    filters,
    sort,
    fetchPlazaList,
    fetchPlazaOutfit,
    copyPlazaOutfit,
  };
});
