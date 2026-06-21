<script setup lang="ts">
/**
 * InboxView (issues 10.1, 14.2) — the message center.
 *
 * 10.1 ships the skeleton + empty state; 10.2 fills it with real
 * weather alerts; 10.3 adds the "推荐 1 套搭配 →" link on weather
 * alerts that have an attached candidate; 10.4 adds the read state
 * + E2E seam. **14.2** extends the view to render *two* alert kinds
 * polymorphically:
 *   - `weather` (10.x) — unchanged card shape: message + temp pair
 *     + optional 推荐 link.
 *   - `outfit_copy` (14) — "你的搭配《xxx》被复制了 N 件" + a
 *     "查看搭配 →" button that auto-marks-read and jumps to the
 *     source outfit's edit page. The recipient is the source outfit
 *     owner (`OutfitCopyAlert.recipient_user_id`); the edit route
 *     is the natural landing because the source outfit is theirs.
 */
import { onMounted } from "vue";
import { useRouter } from "vue-router";
import {
  formatCopyAlertMessage,
  isCopyAlert,
  useInboxStore,
  type InboxItem,
  type OutfitCopyAlert,
  type WeatherAlert,
} from "@/stores/inbox";
import PhoneFrame from "@/components/PhoneFrame.vue";

const inboxStore = useInboxStore();
const router = useRouter();

function openRecommendation(alertId: string) {
  // 10.3: deep-link to the candidate detail view with the alert id
  // in the query string. RecommendCandidateView reads this, fetches
  // the alert, parses candidate_json, and feeds it into the
  // recommendation store.
  router.push({
    name: "recommend-candidate",
    query: { from: "alert", id: alertId },
  });
}

async function openSourceOutfit(alert: OutfitCopyAlert) {
  // 14.2: jump to the source outfit's edit page (the recipient IS
  // the outfit owner). Auto-mark-read first so the bell badge
  // clears on tap — same "click is the read action" pattern as the
  // weather side (10.4). The backend is idempotent so a re-mount
  // (back + forward) is a no-op.
  if (alert.read_at === null) {
    await inboxStore.markRead(alert);
  }
  router.push({
    name: "outfit-edit",
    params: { id: alert.source_outfit_id },
  });
}

async function onWeatherAlertClick(alert: WeatherAlert) {
  // The weather side has two paths: with a candidate (10.3 link) or
  // without (just mark read and stay). We split the two for clarity.
  if (alert.candidate_json) {
    // The deep-link consumer handles mark-read itself (it lives in
    // RecommendCandidateView's onMounted), so we don't double-call.
    openRecommendation(alert.id);
    return;
  }
  if (alert.read_at === null) {
    await inboxStore.markRead(alert);
  }
}

// Reusable date formatter — Chinese locale, both alerts use it.
function formatCreatedAt(iso: string): string {
  return new Date(iso).toLocaleString("zh-CN");
}

onMounted(async () => {
  await inboxStore.fetchInbox();
});
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <RouterLink :to="{ name: 'home' }" class="text-[15px] text-zinc-500">‹ 返回</RouterLink>
      <h1 class="text-xl font-semibold flex-1 text-center">消息中心</h1>
      <span class="w-12"></span>
    </div>

    <div class="flex-1 px-5 flex flex-col">
      <p v-if="inboxStore.error" class="mt-3 text-[15px] text-rose-600">
        {{ inboxStore.error }}
      </p>

      <!-- Empty state. Fires for users with no alerts of either
           kind (common on day 1 of using the app, before any
           temperature swing or any incoming copy event). -->
      <div
        v-if="!inboxStore.loading && inboxStore.alerts.length === 0"
        class="mt-8 text-center"
      >
        <div class="text-4xl">🔔</div>
        <p class="mt-3 text-[15px] text-zinc-500">暂时没有提醒</p>
        <p class="mt-1 text-xs text-zinc-400">
          降温或升温 ≥ 8°C 时,或在广场上的搭配被他人复制时,会在这里提醒你。
        </p>
      </div>

      <!-- 10.x weather alerts + 14.2 outfit-copy alerts. We render
           polymorphically inside the same `<li>` (one card per
           alert, sharing the white-on-zinc ring frame). The branch
           is on `alert.type` so adding a third alert kind in the
           future is a one-block addition here + a new schema in
           the backend. -->
      <ul v-else class="mt-4 flex flex-col gap-3">
        <li
          v-for="alert in inboxStore.alerts"
          :key="alert.id"
          class="p-4 rounded-2xl bg-white ring-1 ring-zinc-200"
        >
          <!-- Weather alert (10.x): direction + temp pair, optional
               推荐 link. The candidate_json deep-link lives in
               10.3 and auto-marks-read in RecommendCandidateView. -->
          <template v-if="!isCopyAlert(alert)">
            <p class="text-[15px] font-medium text-zinc-900">{{ alert.message }}</p>
            <p class="mt-1 text-[11px] text-zinc-500">
              {{ alert.temp_at_push.toFixed(0) }}°C → {{ alert.temp_now.toFixed(0) }}°C
              <span class="mx-1">·</span>
              <span class="text-zinc-400">{{ formatCreatedAt(alert.created_at) }}</span>
            </p>
            <button
              v-if="alert.candidate_json"
              type="button"
              @click="onWeatherAlertClick(alert)"
              class="mt-3 inline-flex items-center gap-1 text-xs font-medium text-zinc-900"
            >
              <span>推荐 1 套搭配</span>
              <span aria-hidden="true">→</span>
            </button>
            <button
              v-else-if="alert.read_at === null"
              type="button"
              @click="onWeatherAlertClick(alert)"
              class="mt-3 inline-flex items-center gap-1 text-xs text-zinc-500"
            >
              <span>标记已读</span>
            </button>
          </template>

          <!-- Outfit-copy alert (14.2): "你的搭配《xxx》被复制了 N
               件" + "查看搭配 →" link. Click jumps to the source
               outfit's edit page (the recipient IS the owner) and
               auto-marks-read. -->
          <template v-else>
            <p class="text-[15px] font-medium text-zinc-900">
              {{ formatCopyAlertMessage(alert) }}
            </p>
            <p class="mt-1 text-[11px] text-zinc-500">
              <span class="text-zinc-400">{{ formatCreatedAt(alert.created_at) }}</span>
            </p>
            <button
              type="button"
              @click="openSourceOutfit(alert)"
              class="mt-3 inline-flex items-center gap-1 text-xs font-medium text-zinc-900"
            >
              <span>查看搭配</span>
              <span aria-hidden="true">→</span>
            </button>
          </template>
        </li>
      </ul>
    </div>
  </PhoneFrame>
</template>