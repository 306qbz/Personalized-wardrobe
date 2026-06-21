/**
 * Inbox Pinia store (issues 10.1, 14.2).
 *
 * 10.1 is the skeleton — `fetchInbox` hits `GET /me/inbox` and stores
 * the response. 10.2 + 10.3 add the weather check + outfit
 * attachment; 10.4 adds the mark-read action + bell badge.
 *
 * **14.2 polymorphism**: the inbox now carries two alert kinds —
 * `weather` (10.x) and `outfit_copy` (issue 14). Each row carries a
 * `type` discriminator so the view can render the right card. We
 * model this as a tagged union (`InboxItem = WeatherAlert |
 * OutfitCopyAlert`) — same shape the backend's
 * `InboxResponse.alerts` serialises (Pydantic's discriminator is the
 * `type` literal on each schema).
 *
 * `unreadCount` is mirrored as a ref so the HomeView bell can render
 * a badge without re-fetching the whole list. The backend computes
 * `unread_count` across BOTH alert kinds, so the badge stays correct
 * when a copy alert is fresh.
 */
import { defineStore } from "pinia";
import { computed, ref } from "vue";
import { api, refreshCsrf } from "@/api/client";

// ---------- types ----------

export type WeatherAlertDirection = "cold_drop" | "heat_spike";

/**
 * A weather alert (issue 10.x). `type` is the discriminator — the
 * backend's `WeatherAlertPublic` defaults the field to `"weather"`,
 * so old responses still type-check. Marked optional in TS so the
 * frontend degrades cleanly when pointed at a pre-14.1 backend.
 */
export interface WeatherAlert {
  type?: "weather";
  id: string;
  direction: WeatherAlertDirection;
  temp_at_push: number;
  temp_now: number;
  delta: number;
  message: string;
  candidate_json: Record<string, unknown> | null;
  created_at: string;
  read_at: string | null;
}

/**
 * A "your outfit was copied" notification (issue 14). The alert
 * message is built in the view (`formatCopyAlertMessage`) from the
 * structured fields rather than read verbatim from the backend —
 * the backend doesn't pre-render the string because the count
 * pluralisation depends on the row's `item_count`.
 *
 * `copier_user_id` is NOT shown in the inbox UI (privacy stance —
 * the only cross-user signal the recipient sees is the item
 * count, matching the issue 13.1 "privacy-first" plaza contract).
 */
export interface OutfitCopyAlert {
  type: "outfit_copy";
  id: string;
  source_outfit_id: string;
  copier_user_id: string;
  source_outfit_name: string;
  item_count: number;
  created_at: string;
  read_at: string | null;
}

/** Tagged union of every alert shape the inbox can carry. */
export type InboxItem = WeatherAlert | OutfitCopyAlert;

/** Narrow by `type` — returns true if `alert` is the weather variant. */
export function isWeatherAlert(
  alert: InboxItem,
): alert is WeatherAlert {
  return alert.type !== "outfit_copy";
}

/** Narrow by `type` — returns true if `alert` is the outfit-copy variant. */
export function isCopyAlert(
  alert: InboxItem,
): alert is OutfitCopyAlert {
  return alert.type === "outfit_copy";
}

export interface InboxResponse {
  alerts: InboxItem[];
  unread_count: number;
}

// ---------- store ----------

export const useInboxStore = defineStore("inbox", () => {
  const alerts = ref<InboxItem[]>([]);
  const unreadCount = ref(0);
  const loading = ref(false);
  const error = ref<string | null>(null);

  const hasUnread = computed(() => unreadCount.value > 0);

  async function fetchInbox(): Promise<void> {
    loading.value = true;
    error.value = null;
    try {
      const res = await api.get<InboxResponse>("/me/inbox");
      alerts.value = res.data.alerts;
      unreadCount.value = res.data.unread_count;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "获取消息失败";
    } finally {
      loading.value = false;
    }
  }

  /**
   * Mark an alert as read (issues 10.4, 14.2). The backend dispatches
   * on `?type=` — we read the discriminator off the alert object so
   * the caller doesn't have to thread a separate type param.
   *
   * Idempotent: re-calling on an already-read alert is a server-side
   * no-op (the original `read_at` is preserved), so the client
   * doesn't need to track "did I mark this yet?" — just call
   * `markRead` on click.
   *
   * On success we splice the updated row back into the local list
   * and recompute `unreadCount` from the local list (cheaper than a
   * full refetch, and the list size is small — `INBOX_PAGE_SIZE=50`).
   */
  async function markRead(alert: InboxItem): Promise<void> {
    try {
      await refreshCsrf();
      const type = isCopyAlert(alert) ? "outfit_copy" : "weather";
      const res = await api.post<InboxItem>(
        `/me/inbox/${alert.id}/read`,
        null,
        { params: { type } },
      );
      // Splice the updated row back into the list (replace in place
      // if present; otherwise prepend as a defensive fallback).
      const idx = alerts.value.findIndex((a) => a.id === alert.id);
      if (idx >= 0) {
        alerts.value[idx] = res.data;
      } else {
        alerts.value.unshift(res.data);
      }
      // Recompute unread count from the local list.
      unreadCount.value = alerts.value.filter((a) => a.read_at === null).length;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "标记已读失败";
    }
  }

  /**
   * Fetch a single alert by id (issues 10.3, 14.2). Used by the
   * `?from=alert&id=...` deep link consumers — currently only
   * `RecommendCandidateView` (weather side). The `type` param is
   * required because the two tables are unrelated (UUIDs collide
   * across them) and the backend dispatches on `?type=`.
   *
   * Returns the alert (concrete shape depends on `type`), or null on
   * 404 / error (the caller can fall back to an empty state).
   */
  async function fetchAlert(
    alertId: string,
    type: "weather" | "outfit_copy",
  ): Promise<InboxItem | null> {
    try {
      const res = await api.get<InboxItem>(
        `/me/inbox/${alertId}`,
        { params: { type } },
      );
      return res.data;
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      error.value = typeof detail === "string" ? detail : "获取提醒失败";
      return null;
    }
  }

  return {
    alerts,
    unreadCount,
    hasUnread,
    loading,
    error,
    fetchInbox,
    markRead,
    fetchAlert,
  };
});

/**
 * Build the display message for an outfit-copy alert (issue 14.2).
 * 1 件 / N 件: pluralise on `item_count`. The backend embeds the
 * source outfit's name at copy time, so the message reflects the
 * name the copier saw, not whatever the author renamed it to later.
 */
export function formatCopyAlertMessage(alert: OutfitCopyAlert): string {
  const unit = alert.item_count === 1 ? "件" : "件";
  return `你的搭配《${alert.source_outfit_name}》被复制了 ${alert.item_count} ${unit}`;
}