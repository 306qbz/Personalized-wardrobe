/**
 * Recommendation Pinia store (issue 07): the "今天穿什么" loop.
 *
 *   recommend({ season, weather_band, occasion, target_date, k })
 *     → POST /recommendations → { candidates, insufficient_wardrobe, ... }
 *
 *   adopt({ item_ids, target_date, name?, occasion?, seasons? })
 *     → POST /recommendations/adopt → { outfit_id, wear_record_id, ... }
 *
 * The store keeps the latest response in `lastResult` so the view can
 * re-render without refetching, and exposes `loading` / `error` like
 * the other stores. `insufficientWardrobe` and `missingCategories`
 * are mirrored as refs for the view's empty-state copy.
 */
import { defineStore } from "pinia";
import { ref } from "vue";
import { api, refreshCsrf } from "@/api/client";
import type { Season } from "@/stores/wardrobe";

export type WeatherBand = "hot" | "warm" | "mild" | "cold" | "freezing";

export interface RecommendCandidateItem {
  id: string;
  name: string | null;
  category: string;
  color_primary: string;
  color_secondary: string | null;
  seasons: Season[];
  tags: string[];
  thickness: number;
  image_url: string;
}

export interface RecommendCandidate {
  id: string;
  items: RecommendCandidateItem[];
  score: number;
  breakdown: Record<string, number | string>;
}

export interface RecommendationResponse {
  candidates: RecommendCandidate[];
  season: Season;
  weather_band: WeatherBand;
  /** Whether the band was derived from a weather provider (`"auto"`)
   *  or taken from the request body (`"manual"`). Issue 09. */
  weather_source: "auto" | "manual";
  occasion: string;
  target_date: string;
  k: number;
  /** True iff the user has zero items in at least one required
   *  category — go add a pair of shoes, etc. UX audit issue B1. */
  insufficient_wardrobe: boolean;
  missing_categories: string[];
  /** True iff the user has all required categories but every item
   *  is too thin for the current weather band. Mutually exclusive
   *  with `insufficient_wardrobe` (see backend orchestrator).
   *  UX audit issue B1. */
  wardrobe_too_light: boolean;
}

export interface Location {
  lat: number;
  lon: number;
}

export interface RecommendInput {
  occasion: string;
  /** Manual weather band. Optional when `location` is provided —
   *  the backend derives a band from the provider response. */
  weather_band?: WeatherBand;
  /** Browser Geolocation coords. When set, the backend will fetch
   *  the current temperature and use the resulting band; a failure
   *  falls back to the manual `weather_band`. */
  location?: Location;
  season?: Season;
  target_date?: string;  // yyyy-mm-dd; defaults to today server-side
  k?: number;
}

export interface AdoptInput {
  item_ids: string[];
  target_date?: string;  // yyyy-mm-dd
  name?: string;
  occasion?: string;
  seasons?: Season[];
}

export interface AdoptResponse {
  outfit_id: string;
  wear_record_id: string;
  target_date: string;
}

export const useRecommendationStore = defineStore("recommendation", () => {
  const lastResult = ref<RecommendationResponse | null>(null);
  const loading = ref(false);
  const error = ref<string | null>(null);

  /**
   * The candidate the user is currently inspecting on the detail page
   * (issue 08). Set by `RecommendView` when the user taps a card, read
   * by `RecommendCandidateView`. Cleared on adopt or when the user
   * navigates back without a chosen candidate.
   *
   * We keep this in the store (not in router state) so a refresh on
   * `/recommend/candidate` still shows the breakdown if the result
   * list is still in memory; the detail view falls back to a "back
   * to 推荐" empty state when nothing is set, which is the right
   * UX for a deep link from elsewhere.
   */
  const selectedCandidate = ref<RecommendCandidate | null>(null);

  function setSelectedCandidate(c: RecommendCandidate | null) {
    selectedCandidate.value = c;
  }

  async function recommend(input: RecommendInput): Promise<RecommendationResponse | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<RecommendationResponse>("/recommendations", {
        occasion: input.occasion,
        weather_band: input.weather_band,
        location: input.location,
        season: input.season,
        target_date: input.target_date,
        k: input.k ?? 5,
      });
      lastResult.value = res.data;
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "推荐失败";
      lastResult.value = null;
      return null;
    } finally {
      loading.value = false;
    }
  }

  async function adopt(input: AdoptInput): Promise<AdoptResponse | null> {
    loading.value = true;
    error.value = null;
    try {
      await refreshCsrf();
      const res = await api.post<AdoptResponse>("/recommendations/adopt", {
        item_ids: input.item_ids,
        target_date: input.target_date,
        name: input.name,
        occasion: input.occasion,
        seasons: input.seasons,
      });
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "采用失败";
      return null;
    } finally {
      loading.value = false;
    }
  }

  return {
    lastResult,
    loading,
    error,
    selectedCandidate,
    setSelectedCandidate,
    recommend,
    adopt,
  };
});
