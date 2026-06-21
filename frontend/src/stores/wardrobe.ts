/**
 * Wardrobe Pinia store: list of the current user's ClothingItems, plus
 * the create / delete / quick-add actions.
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { api, refreshCsrf } from "@/api/client";

export type ClothingCategory =
  | "top" | "bottom" | "outer" | "shoe" | "bag" | "accessory";
export type Season = "spring" | "summer" | "autumn" | "winter";
export type ClothingStatus = "pending" | "confirmed";
export type ClothingSource = "manual" | "cv" | "copied";

export interface ClothingItem {
  id: string;
  name: string | null;
  category: ClothingCategory;
  color_primary: string;
  color_secondary: string | null;
  seasons: Season[];
  tags: string[];
  thickness: number;
  image_url: string;
  status: ClothingStatus;
  source: ClothingSource;
  // Raw CV payload: provider response wrapped under `raw` / `confidence`,
  // or `{"error": "..."}` on failure. Null for items that never went
  // through CV (e.g. manual entry).
  cv_raw_response: { raw: Record<string, unknown>; confidence: Record<string, number> } | { error: string } | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  // Issue 11.3: most recent date the item appeared in a wear record,
  // via any outfit that referenced it. ISO yyyy-mm-dd. null = never
  // worn. The detail page uses this for "上次穿:N 天前" + amber
  // highlight when N > 30.
  last_worn_at: string | null;
}

export interface CreateClothingItemInput {
  file: File;
  name?: string;
  category: ClothingCategory;
  color_primary: string;
  color_secondary?: string;
  seasons: Season[];
  tags?: string[];
  thickness: number;
}

export interface ConfirmClothingItemInput {
  name?: string;
  category?: ClothingCategory;
  color_primary?: string;
  color_secondary?: string | null;
  seasons?: Season[];
  tags?: string[];
  thickness?: number;
}

export const useWardrobeStore = defineStore("wardrobe", () => {
  const items = ref<ClothingItem[]>([]);
  // Items awaiting CV-confirm (issue 04 pending banner). Kept separate from
  // `items` so the wardrobe grid doesn't flicker when we re-fetch pending.
  const pendingItems = ref<ClothingItem[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);

  async function fetchItems(filters?: {
    status?: ClothingStatus;
    category?: ClothingCategory;
    season?: Season;
    color?: string;
    tag?: string;
  }): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const params: Record<string, string> = {};
      if (filters?.status) params.status = filters.status;
      if (filters?.category) params.category = filters.category;
      if (filters?.season) params.season = filters.season;
      if (filters?.color) params.color = filters.color;
      if (filters?.tag) params.tag = filters.tag;
      const res = await api.get<{ items: ClothingItem[]; total: number }>(
        "/clothing-items",
        { params }
      );
      items.value = res.data.items;
    } catch (e: any) {
      error.value = e?.response?.data?.detail ?? "加载衣橱失败";
      items.value = [];
    } finally {
      loading.value = false;
    }
  }

  async function createItem(input: CreateClothingItemInput): Promise<ClothingItem | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const form = new FormData();
      form.append("file", input.file);
      if (input.name) form.append("name", input.name);
      form.append("category", input.category);
      form.append("color_primary", input.color_primary);
      if (input.color_secondary) form.append("color_secondary", input.color_secondary);
      form.append("seasons", input.seasons.join(","));
      if (input.tags && input.tags.length) {
        form.append("tags", input.tags.join(","));
      }
      form.append("thickness", String(input.thickness));

      const res = await api.post<ClothingItem>("/clothing-items", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      items.value = [res.data, ...items.value];
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "录入失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Photo-First entry (issue 03). Posts ONLY the file — backend creates a
   * `pending` item and schedules the CV pipeline. Returns the item so the
   * caller can route to the confirm screen.
   */
  async function createQuick(file: File): Promise<ClothingItem | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const form = new FormData();
      form.append("file", file);
      const res = await api.post<ClothingItem>("/clothing-items/quick", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      pendingItems.value = [res.data, ...pendingItems.value];
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "拍照录入失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  /** PATCH /clothing-items/{id}/confirm with user overrides. */
  async function confirmItem(
    id: string,
    overrides: ConfirmClothingItemInput,
  ): Promise<ClothingItem | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.patch<ClothingItem>(`/clothing-items/${id}/confirm`, overrides);
      // Move from pending → confirmed locally so the banner disappears and
      // the grid shows the freshly-confirmed item.
      pendingItems.value = pendingItems.value.filter((i) => i.id !== id);
      items.value = [res.data, ...items.value.filter((i) => i.id !== id)];
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "确认录入失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  /** GET /clothing-items/{id} — used by the confirm screen to re-fetch the
   *  latest CV-suggested fields while the user is still on the page. */
  async function getItem(id: string): Promise<ClothingItem | null> {
    try {
      const res = await api.get<ClothingItem>(`/clothing-items/${id}`);
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载衣物失败";
      return null;
    }
  }

  /** Fetch pending items into `pendingItems` (does NOT touch `items`, so the
   *  wardrobe grid stays put). Issue 04 pending banner. */
  async function fetchPending(): Promise<void> {
    try {
      const res = await api.get<{ items: ClothingItem[]; total: number }>(
        "/clothing-items",
        { params: { status: "pending" } },
      );
      pendingItems.value = res.data.items;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载待确认失败";
      pendingItems.value = [];
    }
  }

  /** Drop a pending item from the local pendingItems list (after confirm or
   *  delete). Issue 04. */
  function removePending(id: string) {
    pendingItems.value = pendingItems.value.filter((i) => i.id !== id);
  }

  /** PATCH /clothing-items/{id} — text-field update (issue 04 edit page). */
  async function updateItem(
    id: string,
    overrides: ConfirmClothingItemInput,
  ): Promise<ClothingItem | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.patch<ClothingItem>(`/clothing-items/${id}`, overrides);
      items.value = items.value.map((i) => (i.id === id ? res.data : i));
      pendingItems.value = pendingItems.value.filter((i) => i.id !== id);
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "更新失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  /** POST /clothing-items/{id}/image — image swap (issue 04). */
  async function swapImage(id: string, file: File): Promise<ClothingItem | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const form = new FormData();
      form.append("file", file);
      const res = await api.post<ClothingItem>(`/clothing-items/${id}/image`, form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      items.value = items.value.map((i) => (i.id === id ? res.data : i));
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "更换图片失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  async function deleteItem(id: string): Promise<boolean> {
    try {
      await api.delete(`/clothing-items/${id}`);
      items.value = items.value.filter((i) => i.id !== id);
      pendingItems.value = pendingItems.value.filter((i) => i.id !== id);
      return true;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "删除失败";
      return false;
    }
  }

  return {
    items,
    pendingItems,
    loading,
    error,
    fetchItems,
    fetchPending,
    removePending,
    createItem,
    createQuick,
    confirmItem,
    getItem,
    updateItem,
    swapImage,
    deleteItem,
  };
});
