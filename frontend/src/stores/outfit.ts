/**
 * Outfit Pinia store: list / create / edit / delete / 我的场合.
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { api, refreshCsrf } from "@/api/client";
import type { ClothingItem, Season } from "@/stores/wardrobe";

export interface Outfit {
  id: string;
  name: string;
  item_ids: string[];
  occasion: string;
  seasons: Season[];
  is_public: boolean;
  // Issue 06: number of wear records referencing this outfit.
  wear_count: number;
  // Issue 11.3: most recent date the user wore this outfit. ISO
  // yyyy-mm-dd. null = never worn. The edit / detail pages use this
  // for "上次穿:N 天前" + amber highlight when N > 30.
  last_worn_at: string | null;
  // Issue 12.1: when this outfit first went public (ISO). null while
  // private. Stable across subsequent publishes — clearing requires
  // unpublish then publish again. Feeds the plaza browse order in
  // issue 13 (ORDER BY published_at DESC).
  published_at: string | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface CreateOutfitInput {
  name: string;
  item_ids: string[];
  occasion: string;
  seasons: Season[];
}

export interface UpdateOutfitInput {
  name?: string;
  item_ids?: string[];
  occasion?: string;
  seasons?: Season[];
}

export interface MyOccasions {
  fixed: string[];
  custom: string[];
}

// Re-export so views can import everything from one place.
export type { ClothingItem };

export const useOutfitStore = defineStore("outfit", () => {
  const items = ref<Outfit[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);

  const myOccasions = ref<MyOccasions>({ fixed: [], custom: [] });

  async function fetchOutfits(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const res = await api.get<{ items: Outfit[]; total: number }>("/outfits");
      items.value = res.data.items;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载搭配失败";
      items.value = [];
    } finally {
      loading.value = false;
    }
  }

  async function fetchMyOccasions(): Promise<void> {
    try {
      const res = await api.get<MyOccasions>("/outfits/occasions");
      myOccasions.value = res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载我的场合失败";
      myOccasions.value = { fixed: [], custom: [] };
    }
  }

  async function createOutfit(payload: CreateOutfitInput): Promise<Outfit | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<Outfit>("/outfits", payload);
      items.value = [res.data, ...items.value];
      // Refetch 我的场合 so a freshly-typed custom value appears.
      await fetchMyOccasions();
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "创建搭配失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  async function getOutfit(id: string): Promise<Outfit | null> {
    try {
      const res = await api.get<Outfit>(`/outfits/${id}`);
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "加载搭配失败";
      return null;
    }
  }

  async function updateOutfit(id: string, overrides: UpdateOutfitInput): Promise<Outfit | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.patch<Outfit>(`/outfits/${id}`, overrides);
      items.value = items.value.map((o) => (o.id === id ? res.data : o));
      await fetchMyOccasions();
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "更新搭配失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  async function deleteOutfit(id: string): Promise<boolean> {
    try {
      await api.delete(`/outfits/${id}`);
      items.value = items.value.filter((o) => o.id !== id);
      return true;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "删除搭配失败";
      return false;
    }
  }

  /**
   * Create a fresh outfit by cloning the items from a wear record
   * (issue 11.1 + 11.4, user story 43). The new outfit has the
   * user-provided name / occasion / seasons; the items come from
   * the wear record's source outfit. On success the new outfit is
   * prepended to `items` so the user immediately sees it in
   * /outfits.
   *
   * Failure modes the caller should handle:
   *   - 404 → "记录不存在" (deleted, or another user's)
   *   - 400 → bad item_ids (one of the source items was soft-deleted
   *     between mark and reuse)
   *   - 422 → body validation (empty name / no seasons)
   */
  async function fromWearRecord(
    wearRecordId: string,
    payload: { name: string; occasion: string; seasons: Season[] },
  ): Promise<Outfit | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<Outfit>(
        `/outfits/from-wear-record/${wearRecordId}`,
        payload,
      );
      items.value = [res.data, ...items.value];
      // A custom occasion may have been typed in the modal — refetch
      // so it shows up in the chip list immediately.
      await fetchMyOccasions();
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "保存搭配失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Flip an outfit between public and private (issue 12.1, user
   * story 51, ADR-0002).
   *
   * - `publish=true` → POST /outfits/{id}/publish. Refuses with 400
   *   `"already published"` if the outfit is already public (no
   *   silent timestamp overwrite; the feed position stays stable).
   * - `publish=false` → POST /outfits/{id}/unpublish. Refuses with
   *   400 `"not published"` if it's already private.
   *
   * On success the matching entry in `items` is replaced with the
   * server's response so `is_public` / `published_at` reflect the
   * new state everywhere the list is rendered.
   */
  async function togglePublish(
    outfitId: string,
    publish: boolean,
  ): Promise<Outfit | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const path = publish ? "publish" : "unpublish";
      const res = await api.post<Outfit>(`/outfits/${outfitId}/${path}`);
      items.value = items.value.map((o) => (o.id === outfitId ? res.data : o));
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value =
        typeof detail === "string" ? detail : publish ? "公开失败" : "收回失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  /**
   * How many times an outfit has been copied to other wardrobes
   * (issue 12.1, user story 51). Returns 0 on any failure (404 for
   * cross-user, network error, etc.) — the chip's fallback value is
   * "被复制 0 次", so silently returning 0 keeps the UI calm.
   *
   * The endpoint is owner-only; the caller doesn't need to gate
   * before calling.
   */
  async function fetchCopyCount(outfitId: string): Promise<number> {
    try {
      const res = await api.get<{ count: number }>(
        `/outfits/${outfitId}/copy-count`,
      );
      return typeof res.data.count === "number" ? res.data.count : 0;
    } catch {
      return 0;
    }
  }

  return {
    items,
    loading,
    error,
    myOccasions,
    fetchOutfits,
    fetchMyOccasions,
    createOutfit,
    getOutfit,
    updateOutfit,
    deleteOutfit,
    fromWearRecord,
    togglePublish,
    fetchCopyCount,
  };
});