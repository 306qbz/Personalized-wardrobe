<script setup lang="ts">
/**
 * RecommendCandidateView (issue 08 + 10.3 + 10.4): "为什么是它" drill-down.
 *
 *   1. The user lands here from a tap on a candidate card in
 *      `RecommendView` (issue 08) — the candidate is in
 *      `useRecommendationStore.selectedCandidate` (set by the list
 *      before navigation; not in the URL because the index is only
 *      stable within a single response).
 *      OR — from a tap on "推荐 1 套搭配" in the inbox
 *      (issue 10.3) — `?from=alert&id=<alert_id>` in the URL.
 *      In that case we fetch the alert, parse its `candidate_json`,
 *      and push it into the recommendation store so the rest of
 *      the view (4 axis rows, adopt flow) works the same. The
 *      detail-page mount also auto-calls `markRead` (issue 10.4)
 *      to drop the unread badge — the spec is explicit that
 *      "opening the detail view IS the read action", with no
 *      separate "mark as read" button.
 *   2. Top: big total score + thin meta line (occasion / band / date).
 *   3. Mid: 4 rows, one per axis (color / occasion / novelty /
 *      cold_outer). Each row has label + 0-100 progress bar +
 *      raw value + 1-line explanation parsed from the candidate's
 *      `_notes` string.
 *   4. Bottom: "采用此搭配" → confirm dialog → adopt → /wear/history.
 *      The adopt flow reuses `useRecommendationStore.adopt`, same
 *      as the list view. For the alert deep link, the target date
 *      falls back to today (the alert didn't carry a target date).
 *
 *   No-candidate state: if the user deep-links here without going
 *   through /recommend first (refresh, shared URL, etc.) we show
 *   a "返回" empty state rather than 404 — the URL is
 *   session-scoped, so a 404 would be the wrong shape.
 */
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  useRecommendationStore,
  type RecommendCandidate,
} from "@/stores/recommendation";
import { useInboxStore } from "@/stores/inbox";
import { AXES, parseNotes, scoreToPercent, sumBreakdown } from "@/utils/recommendation";
import PhoneFrame from "@/components/PhoneFrame.vue";

const router = useRouter();
const route = useRoute();
const recStore = useRecommendationStore();
const inboxStore = useInboxStore();

// The candidate is read from the store, not the route, so a refresh
// while looking at the detail view doesn't lose the breakdown. If
// the user deep-linked here, we render an empty state.
const candidate = computed<RecommendCandidate | null>(
  () => recStore.selectedCandidate,
);

const notesMap = computed(() => parseNotes(candidate.value?.breakdown._notes as string | undefined));
const totalRaw = computed(() => (candidate.value ? sumBreakdown(candidate.value) : 0));

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000";
function imageSrc(url: string): string {
  if (!url) return "";
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

const CATEGORY_LABELS: Record<string, string> = {
  top: "上装",
  bottom: "下装",
  outer: "外套",
  shoe: "鞋",
  bag: "包",
  accessory: "配饰",
};

const confirming = ref(false);
// True while we're hydrating the candidate from an `?from=alert&id=…`
// deep link. Used to suppress the "back to 推荐" empty state during
// the brief moment between mount and store update.
const hydrating = ref(false);

async function onAdopt() {
  if (!candidate.value) return;
  confirming.value = true;
}

function cancelAdopt() {
  confirming.value = false;
}

async function confirmAdopt() {
  if (!candidate.value) return;
  // Use the date the user picked on the list page (echoed in
  // lastResult); if that's gone (refresh, or came from the inbox),
  // fall back to today.
  const target = recStore.lastResult?.target_date;
  const res = await recStore.adopt({
    item_ids: candidate.value.items.map((i) => i.id),
    target_date: target,
  });
  confirming.value = false;
  if (res) {
    // Adopt succeeded — clear the selection and route to history.
    recStore.setSelectedCandidate(null);
    router.push({ name: "wear-history" });
  }
}

function onBack() {
  // If the user came from the inbox, "back" returns there. Otherwise
  // (deep link from a stale state, or fresh visit) send them to
  // /recommend.
  recStore.setSelectedCandidate(null);
  if (route.query.from === "alert") {
    router.push({ name: "inbox" });
  } else {
    router.push({ name: "recommend" });
  }
}

onMounted(async () => {
  // 10.3: hydrate from the inbox deep link. The store already has a
  // candidate (set by the list view on /recommend), so we only need
  // to fetch when `?from=alert` is in the URL. 14.2: pass the
  // discriminator type so the backend dispatches to the right table
  // (weather-only at this view today).
  if (route.query.from === "alert" && typeof route.query.id === "string") {
    hydrating.value = true;
    const alert = await inboxStore.fetchAlert(route.query.id, "weather");
    if (alert && alert.type !== "outfit_copy") {
      if (alert.candidate_json) {
        // The orchestrator wrote the same shape the list view hands
        // the store, so a direct cast is type-safe. We `as unknown as
        // RecommendCandidate` to skip re-validating the breakdown dict
        // (which can contain string `_notes` that wouldn't match the
        // type's number signature).
        recStore.setSelectedCandidate(
          alert.candidate_json as unknown as RecommendCandidate,
        );
      }
      // Auto-mark-read (issue 10.4). The spec is explicit: there's
      // no separate "mark as read" button — opening the detail
      // view IS the read action. The backend is idempotent, so a
      // re-mount (e.g. back + forward navigation) is a no-op rather
      // than a duplicate-write. We only mark if the alert is
      // currently unread, to avoid a wasted HTTP call. 14.2: pass
      // the alert object so the store can read the type for the
      // `?type=` dispatch.
      if (alert.read_at === null) {
        await inboxStore.markRead(alert);
      }
    }
    hydrating.value = false;
  }
});
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="onBack" class="text-[15px] text-zinc-500">返回</button>
      <h1 class="text-base font-semibold flex-1 text-center">为什么是它</h1>
      <span class="w-8" />
    </div>

    <div v-if="hydrating" class="flex-1 px-5 pt-10 text-center">
      <p class="text-[15px] text-zinc-500">正在加载推荐...</p>
    </div>

    <div v-else-if="!candidate" class="flex-1 px-5 pt-10 text-center">
      <p class="text-[15px] text-zinc-500">还没有选中的候选。</p>
      <button
        @click="onBack"
        class="mt-4 inline-block px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
      >
        返回
      </button>
    </div>

    <div v-else class="flex-1 overflow-y-auto px-5 pb-6">
      <!-- Big total -->
      <div class="mt-2 p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200 text-center">
        <p class="text-xs text-zinc-500">综合得分</p>
        <p class="mt-1 text-4xl font-semibold text-zinc-900">
          {{ candidate.score.toFixed(1) }}
        </p>
        <p class="mt-1 text-[10px] text-zinc-400">
          分项之和 {{ totalRaw.toFixed(1) }}
        </p>
        <div
          v-if="recStore.lastResult"
          class="mt-2 flex flex-wrap items-center justify-center gap-1.5"
        >
          <span
            class="px-2 py-0.5 rounded-full bg-zinc-900 text-white text-[10px]"
          >
            {{ recStore.lastResult.occasion }}
          </span>
          <span
            v-for="it in candidate.items"
            :key="it.id"
            class="px-2 py-0.5 rounded-full bg-white text-zinc-700 ring-1 ring-zinc-200 text-[10px]"
          >
            {{ it.name || CATEGORY_LABELS[it.category] || it.category }}
          </span>
        </div>
      </div>

      <!-- 4 axis rows -->
      <ul class="mt-5 flex flex-col gap-3">
        <li
          v-for="ax in AXES"
          :key="ax.key"
          class="p-3 rounded-2xl bg-white ring-1 ring-zinc-200"
        >
          <div class="flex items-baseline justify-between">
            <p class="text-[15px] font-medium text-zinc-900">{{ ax.label }}</p>
            <p class="text-xs text-zinc-500">
              {{ Number(candidate.breakdown[ax.key] ?? 0).toFixed(1) }}
              <span class="text-zinc-400">/ {{ ax.max }}</span>
            </p>
          </div>
          <p class="mt-0.5 text-[10px] text-zinc-400">{{ ax.hint }}</p>
          <div class="mt-2 h-2 rounded-full bg-zinc-100 overflow-hidden">
            <div
              :class="['h-full rounded-full transition-all', ax.barClass]"
              :style="{
                width:
                  scoreToPercent(Number(candidate.breakdown[ax.key] ?? 0), ax) + '%',
              }"
            />
          </div>
          <p class="mt-2 text-xs text-zinc-600">
            {{ notesMap[ax.key] || "—" }}
          </p>
        </li>
      </ul>

      <button
        @click="onAdopt"
        class="mt-5 w-full py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium"
      >
        采用此搭配
      </button>
    </div>

    <!-- Adopt confirm dialog -->
    <div
      v-if="confirming"
      class="absolute inset-0 z-10 flex items-end bg-black/40"
      @click.self="cancelAdopt"
    >
      <div class="w-full bg-white rounded-t-3xl p-5 pb-8">
        <p class="text-base font-semibold text-zinc-900">确认今天穿这套?</p>
        <p class="mt-1 text-xs text-zinc-500">
          将创建一个名为「推荐于 {{ recStore.lastResult?.target_date ?? new Date().toISOString().slice(0, 10) }}」的搭配,并标记该日期的穿着。
        </p>
        <div class="mt-3 grid grid-cols-2 gap-2">
          <div
            v-for="it in (candidate?.items || []).slice(0, 4)"
            :key="it.id"
            class="aspect-square rounded-lg bg-zinc-100 overflow-hidden"
          >
            <img
              v-if="it.image_url"
              :src="imageSrc(it.image_url)"
              :alt="it.name ?? '衣物'"
              class="w-full h-full object-cover"
            />
          </div>
        </div>
        <div class="mt-4 flex gap-2">
          <button
            @click="cancelAdopt"
            class="flex-1 py-2.5 rounded-xl border border-zinc-300 text-[15px] text-zinc-700 bg-white"
          >
            再看看
          </button>
          <button
            @click="confirmAdopt"
            class="flex-1 py-2.5 rounded-xl bg-zinc-900 text-white text-[15px] font-medium"
          >
            确认采用
          </button>
        </div>
      </div>
    </div>
  </PhoneFrame>
</template>
