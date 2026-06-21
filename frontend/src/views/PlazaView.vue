<script setup lang="ts">
/**
 * PlazaView (issue 13.2) — browse public outfits from other users.
 *
 * Layout:
 *   header (back / 灵感广场 / 占位)
 *   sort segmented control (issue 15.2: 最新 / 最多复制)
 *   occasion filter chips (horizontal scroll, single-select)
 *   season filter chips (horizontal scroll, single-select)
 *   card list (PlazaOutfitCard) with "加载更多" button
 *   empty state when no results
 */
import { computed, onMounted } from "vue";
import PlazaOutfitCard from "@/components/PlazaOutfitCard.vue";
import {
  usePlazaStore,
  PLAZA_SORT_RECENT,
  PLAZA_SORT_POPULAR,
  type PlazaSort,
} from "@/stores/plaza";
import type { Season } from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const plazaStore = usePlazaStore();

const OCCASIONS: { value: string | null; label: string }[] = [
  { value: null, label: "全部" },
  { value: "上班", label: "上班" },
  { value: "休闲", label: "休闲" },
  { value: "正式", label: "正式" },
  { value: "运动", label: "运动" },
  { value: "约会", label: "约会" },
];

const SEASONS: { value: Season | null; label: string }[] = [
  { value: null, label: "全部" },
  { value: "spring", label: "春" },
  { value: "summer", label: "夏" },
  { value: "autumn", label: "秋" },
  { value: "winter", label: "冬" },
];

// Issue 15.2: sort is a "view mode" with no "all" value, so it's a
// segmented control (not a chip row like the filters above). The two
// modes map 1:1 to the backend's `PLAZA_SORT_RECENT` / `PLAZA_SORT_POPULAR`
// constants; the store omits the `sort` param from the URL when it's
// the default `recent`, so the network shape stays byte-identical to
// 13.2 when the user lands on the default.
const SORTS: { value: PlazaSort; label: string }[] = [
  { value: PLAZA_SORT_RECENT, label: "最新" },
  { value: PLAZA_SORT_POPULAR, label: "最多复制" },
];

function setOccasion(v: string | null) {
  if (plazaStore.filters.occasion === v) return;
  plazaStore.filters.occasion = v;
  plazaStore.fetchPlazaList();
}

function setSeason(v: Season | null) {
  if (plazaStore.filters.season === v) return;
  plazaStore.filters.season = v;
  plazaStore.fetchPlazaList();
}

function setSort(v: PlazaSort) {
  if (plazaStore.sort === v) return;
  plazaStore.sort = v;
  plazaStore.fetchPlazaList();
}

function loadMore() {
  plazaStore.fetchPlazaList({ append: true });
}

const hasMore = computed(() => plazaStore.items.length < plazaStore.total);
const isInitialLoading = computed(
  () => plazaStore.loading && plazaStore.items.length === 0,
);

onMounted(() => {
  // Defensive: only fetch if the store is empty (e.g. user navigated
  // back into /plaza). Returning to a populated list shouldn't
  // re-trigger a network round-trip.
  if (plazaStore.items.length === 0) {
    plazaStore.fetchPlazaList();
  }
});
</script>

<template>
  <PhoneFrame>
    <div
      class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700"
    >
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <RouterLink :to="{ name: 'home' }" class="text-[15px] text-zinc-500"
        >‹ 返回</RouterLink
      >
      <h1 class="text-xl font-semibold flex-1 text-center">灵感广场</h1>
      <span class="w-12"></span>
    </div>

    <div class="px-5 pt-1 flex flex-col gap-2">
      <!-- sort segmented control (issue 15.2). Two equal-width tabs;
           the active one fills with zinc-900, the inactive stays
           white with a zinc-200 ring. Tapping the active tab is a
           no-op (the store guards re-fetches in setSort). -->
      <div class="flex gap-1 p-0.5 rounded-xl bg-zinc-100 ring-1 ring-zinc-200">
        <button
          v-for="s in SORTS"
          :key="s.value"
          type="button"
          @click="setSort(s.value)"
          :class="[
            'flex-1 py-1.5 rounded-lg text-[12px] font-medium transition',
            plazaStore.sort === s.value
              ? 'bg-white text-zinc-900 ring-1 ring-zinc-200 shadow-sm'
              : 'text-zinc-500',
          ]"
        >
          {{ s.label }}
        </button>
      </div>
      <!-- occasion filter row -->
      <div class="flex gap-1.5 overflow-x-auto -mx-1 px-1 pb-1">
        <button
          v-for="o in OCCASIONS"
          :key="o.label"
          type="button"
          @click="setOccasion(o.value)"
          :class="[
            'flex-none px-3 py-1 rounded-full text-[11px] ring-1 transition',
            plazaStore.filters.occasion === o.value
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-600 ring-zinc-200',
          ]"
        >
          {{ o.label }}
        </button>
      </div>
      <!-- season filter row -->
      <div class="flex gap-1.5 overflow-x-auto -mx-1 px-1 pb-1">
        <button
          v-for="s in SEASONS"
          :key="s.label"
          type="button"
          @click="setSeason(s.value)"
          :class="[
            'flex-none px-3 py-1 rounded-full text-[11px] ring-1 transition',
            plazaStore.filters.season === s.value
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-600 ring-zinc-200',
          ]"
        >
          {{ s.label }}
        </button>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <p
        v-if="plazaStore.error"
        class="mt-3 text-[15px] text-rose-600"
      >
        {{ plazaStore.error }}
      </p>

      <p
        v-if="isInitialLoading"
        class="mt-6 text-center text-[15px] text-zinc-400"
      >
        加载中…
      </p>

      <div
        v-else-if="plazaStore.items.length === 0"
        class="mt-10 text-center text-[15px] text-zinc-400"
      >
        <div class="text-4xl">🌿</div>
        <p class="mt-3">广场还没有公开的搭配</p>
        <p class="mt-1 text-xs text-zinc-400">
          把自己的搭配公开到广场,让别人也能复制。
        </p>
        <!-- UX 审计 P3 优化 9:新用户看到空状态时,直接给一个跳转到
             搭配列表(可在那里发布)的 CTA,而不是被动等待内容出现。 -->
        <RouterLink
          :to="{ name: 'outfits' }"
          class="mt-4 inline-block px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
        >
          点此去发布 →
        </RouterLink>
      </div>

      <ul v-else class="mt-3 flex flex-col gap-3">
        <li v-for="o in plazaStore.items" :key="o.id">
          <PlazaOutfitCard :outfit="o" />
        </li>
      </ul>

      <div v-if="hasMore" class="mt-4 flex justify-center">
        <button
          type="button"
          :disabled="plazaStore.loading"
          @click="loadMore"
          class="px-4 py-2 rounded-xl bg-zinc-100 text-zinc-700 text-[15px] ring-1 ring-zinc-200 disabled:opacity-50"
        >
          {{ plazaStore.loading ? "加载中…" : "加载更多" }}
        </button>
      </div>
    </div>
  </PhoneFrame>
</template>
