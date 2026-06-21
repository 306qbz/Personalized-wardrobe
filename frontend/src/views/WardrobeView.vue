<script setup lang="ts">
/**
 * Wardrobe grid (issue 04, extended in issue 06).
 *
 * - Lists `status=confirmed` items, ordered by created_at desc (backend default).
 * - Filters: category / season / color / tag, individually or combined.
 *   All four live in the URL query string so refresh / share-link preserves them.
 * - Pending items (from CV quick-add that haven't been confirmed) are shown
 *   in a banner at the top — each links to its confirm screen.
 * - Tapping a card opens the edit page.
 * - Cold-start hint ("再录入 N 件,推荐会更准") shows when < 5 confirmed items.
 * - "最近穿过" badge (issue 06) on any item referenced by a WearRecord in
 *   the last 7 days. Driven by `useWearStore.recentlyWornItemIds`, which
 *   is populated alongside the item fetch in `onMounted`.
 */
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import {
  useWardrobeStore,
  type ClothingCategory,
  type Season,
} from "@/stores/wardrobe";
import { useWearStore } from "@/stores/wear";
import PhoneFrame from "@/components/PhoneFrame.vue";

const wardrobe = useWardrobeStore();
const wear = useWearStore();
const route = useRoute();
const router = useRouter();

const CATEGORIES: { value: ClothingCategory; label: string }[] = [
  { value: "top", label: "上装" },
  { value: "bottom", label: "下装" },
  { value: "outer", label: "外套" },
  { value: "shoe", label: "鞋" },
  { value: "bag", label: "包" },
  { value: "accessory", label: "配饰" },
];

const SEASONS: { value: Season; label: string }[] = [
  { value: "spring", label: "春" },
  { value: "summer", label: "夏" },
  { value: "autumn", label: "秋" },
  { value: "winter", label: "冬" },
];

const COLOR_BASES = ["白", "黑", "灰", "米", "棕", "红", "橙", "黄", "绿", "蓝", "紫", "粉"];
const COLOR_MODIFIERS = ["", "深", "浅", "亮", "暗"];
const COLOR_OPTIONS: string[] = (() => {
  const out: string[] = [];
  for (const base of COLOR_BASES) for (const mod of COLOR_MODIFIERS) out.push(mod + base);
  return out;
})();

// Filter state — mirror URL query so refresh / deep-link works.
const categoryFilter = ref<ClothingCategory | "">(
  (route.query.cat as ClothingCategory) || "",
);
const seasonFilter = ref<Season | "">((route.query.season as Season) || "");
const colorFilter = ref<string>((route.query.color as string) || "");
const tagFilter = ref<string>((route.query.tag as string) || "");

const fabOpen = ref(false);
const coldStartThreshold = 5;

const showColdStart = computed(
  () =>
    !wardrobe.loading &&
    !hasActiveFilter.value &&
    wardrobe.items.length > 0 &&
    wardrobe.items.length < coldStartThreshold,
);

const hasActiveFilter = computed(
  () =>
    !!categoryFilter.value ||
    !!seasonFilter.value ||
    !!colorFilter.value ||
    !!tagFilter.value,
);

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";
function imageSrc(url: string): string {
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

/** Sync URL query <-> local filter refs. One direction is enough for typical
 *  flows (user changes a filter → push to URL → re-fetch), but we also watch
 *  the URL so back-button navigation restores state. */
function syncUrlFromFilters() {
  const query: Record<string, string> = {};
  if (categoryFilter.value) query.cat = categoryFilter.value;
  if (seasonFilter.value) query.season = seasonFilter.value;
  if (colorFilter.value) query.color = colorFilter.value;
  if (tagFilter.value) query.tag = tagFilter.value;
  router.replace({ query });
}

async function fetchConfirmed() {
  await wardrobe.fetchItems({
    status: "confirmed",
    category: categoryFilter.value || undefined,
    season: seasonFilter.value || undefined,
    color: colorFilter.value || undefined,
    tag: tagFilter.value || undefined,
  });
}

onMounted(async () => {
  // Parallel — pendingItems lives in a separate ref, so neither overwrites the other.
  // The wear fetch populates the "最近穿过" set for the badge (issue 06).
  await Promise.all([wardrobe.fetchPending(), fetchConfirmed(), wear.fetchRecent()]);
});

watch([categoryFilter, seasonFilter, colorFilter, tagFilter], async () => {
  syncUrlFromFilters();
  await fetchConfirmed();
});

watch(
  () => route.query,
  (q) => {
    // External navigation (back/forward, link click) — pull query into refs.
    const nextCat = (q.cat as ClothingCategory) || "";
    const nextSeason = (q.season as Season) || "";
    const nextColor = (q.color as string) || "";
    const nextTag = (q.tag as string) || "";
    if (nextCat !== categoryFilter.value) categoryFilter.value = nextCat;
    if (nextSeason !== seasonFilter.value) seasonFilter.value = nextSeason;
    if (nextColor !== colorFilter.value) colorFilter.value = nextColor;
    if (nextTag !== tagFilter.value) tagFilter.value = nextTag;
  },
);

function clearFilters() {
  categoryFilter.value = "";
  seasonFilter.value = "";
  colorFilter.value = "";
  tagFilter.value = "";
}

function toggleFab() {
  fabOpen.value = !fabOpen.value;
}
function closeFab() {
  fabOpen.value = false;
}

async function onDelete(id: string, ev: Event) {
  // The card click navigates to edit; intercept the delete-button click so
  // it doesn't also fire the navigation.
  ev.stopPropagation();
  if (!confirm("删除这件衣物?历史穿着记录会保留,但衣橱和推荐中不再出现。")) return;
  await wardrobe.deleteItem(id);
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center justify-between">
      <h1 class="text-xl font-semibold">我的衣橱</h1>
      <RouterLink :to="{ name: 'home' }" class="text-xs text-zinc-500">返回</RouterLink>
    </div>

    <!-- Filter bar — UX 审计 P2 优化 3:chip 多选(单值版本)。
         视觉:水平滚动 chip 行,点击切换选中。tag 留 text input。
         底部 "清空" 按钮 (hasActiveFilter 时显示)。 -->
    <div class="px-5 pb-2 flex flex-col gap-2">
      <div class="flex gap-1.5 overflow-x-auto pb-1">
        <!-- Category chips: 首项 "全部" 用于清除该类筛选 -->
        <button
          type="button"
          @click="categoryFilter = ''"
          :class="[
            'shrink-0 px-3 py-1.5 rounded-full text-xs ring-1',
            categoryFilter === ''
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-600 ring-zinc-200',
          ]"
        >全部</button>
        <button
          v-for="c in CATEGORIES"
          :key="c.value"
          type="button"
          @click="categoryFilter = categoryFilter === c.value ? '' : c.value"
          :class="[
            'shrink-0 px-3 py-1.5 rounded-full text-xs ring-1',
            categoryFilter === c.value
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-700 ring-zinc-200',
          ]"
        >{{ c.label }}</button>
      </div>
      <div class="flex gap-1.5 overflow-x-auto pb-1">
        <button
          type="button"
          @click="seasonFilter = ''"
          :class="[
            'shrink-0 px-3 py-1.5 rounded-full text-xs ring-1',
            seasonFilter === ''
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-600 ring-zinc-200',
          ]"
        >全部</button>
        <button
          v-for="s in SEASONS"
          :key="s.value"
          type="button"
          @click="seasonFilter = seasonFilter === s.value ? '' : s.value"
          :class="[
            'shrink-0 px-3 py-1.5 rounded-full text-xs ring-1',
            seasonFilter === s.value
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-700 ring-zinc-200',
          ]"
        >{{ s.label }}</button>
      </div>
      <div class="flex gap-1.5 overflow-x-auto pb-1">
        <button
          type="button"
          @click="colorFilter = ''"
          :class="[
            'shrink-0 px-3 py-1.5 rounded-full text-xs ring-1',
            colorFilter === ''
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-600 ring-zinc-200',
          ]"
        >全部</button>
        <button
          v-for="c in COLOR_OPTIONS"
          :key="c"
          type="button"
          @click="colorFilter = colorFilter === c ? '' : c"
          :class="[
            'shrink-0 px-3 py-1.5 rounded-full text-xs ring-1',
            colorFilter === c
              ? 'bg-zinc-900 text-white ring-zinc-900'
              : 'bg-white text-zinc-700 ring-zinc-200',
          ]"
        >{{ c }}</button>
      </div>
      <div class="flex gap-2 items-center">
        <input
          v-model="tagFilter"
          type="text"
          placeholder="按 tag 筛选"
          class="flex-1 text-xs px-3 py-1.5 rounded-lg border border-zinc-200 bg-white outline-none"
        />
        <button
          v-if="hasActiveFilter"
          @click="clearFilters"
          class="shrink-0 text-xs px-3 py-1.5 rounded-full bg-zinc-100 text-zinc-700 ring-1 ring-zinc-200"
        >
          清空
        </button>
      </div>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <!-- Pending banner -->
      <RouterLink
        v-if="wardrobe.pendingItems.length > 0"
        :to="{ name: 'confirm-clothing', params: { id: wardrobe.pendingItems[0].id } }"
        class="mt-3 block p-3 rounded-xl bg-amber-50 text-amber-800 text-xs ring-1 ring-amber-200"
      >
        待确认 {{ wardrobe.pendingItems.length }} 件 →
      </RouterLink>

      <p v-if="wardrobe.loading" class="mt-6 text-center text-[15px] text-zinc-400">加载中…</p>

      <div
        v-else-if="wardrobe.items.length === 0 && !hasActiveFilter"
        class="mt-10 text-center text-[15px] text-zinc-400"
      >
        衣橱还是空的
        <div class="mt-4 flex flex-col gap-2">
          <RouterLink
            :to="{ name: 'quick-add-clothing' }"
            class="inline-block px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
          >
            拍照录入第一件
          </RouterLink>
          <RouterLink
            :to="{ name: 'add-clothing' }"
            class="inline-block px-4 py-2 rounded-xl border border-zinc-300 text-zinc-700 text-[15px]"
          >
            手动录入
          </RouterLink>
        </div>
      </div>

      <div
        v-else-if="wardrobe.items.length === 0 && hasActiveFilter"
        class="mt-10 text-center text-[15px] text-zinc-400"
      >
        没有匹配的衣物
        <div class="mt-3">
          <button
            @click="clearFilters"
            class="inline-block px-4 py-2 rounded-xl border border-zinc-300 text-zinc-700 text-[15px]"
          >
            清空筛选
          </button>
        </div>
      </div>

      <p
        v-else-if="showColdStart"
        class="mt-3 p-3 rounded-xl bg-amber-50 text-amber-800 text-xs ring-1 ring-amber-200"
      >
        再录入 {{ coldStartThreshold - wardrobe.items.length }} 件衣物,推荐会更准。
      </p>

      <ul v-else-if="wardrobe.items.length > 0" class="mt-3 grid grid-cols-2 gap-3">
        <li
          v-for="item in wardrobe.items"
          :key="item.id"
          class="rounded-2xl overflow-hidden bg-zinc-50 ring-1 ring-zinc-200"
        >
          <RouterLink
            :to="{ name: 'edit-clothing', params: { id: item.id } }"
            class="block"
          >
            <div class="aspect-square bg-zinc-100 ring-1 ring-zinc-200/40 overflow-hidden relative">
              <img
                :src="imageSrc(item.image_url)"
                :alt="item.name ?? '衣物'"
                class="w-full h-full object-cover"
              />
              <span
                v-if="wear.recentlyWornItemIds.has(item.id)"
                class="absolute top-1 left-1 px-1.5 py-0.5 rounded-full bg-emerald-500 text-white text-[10px] font-medium"
              >
                最近穿过
              </span>
            </div>
            <div class="p-2">
              <p class="text-xs font-medium text-zinc-900 truncate">
                {{ item.name ?? "未命名" }}
              </p>
              <p class="text-[10px] text-zinc-500 mt-0.5">
                {{ CATEGORIES.find(c => c.value === item.category)?.label }} ·
                主色 {{ item.color_primary }}
              </p>
            </div>
          </RouterLink>
          <div class="px-2 pb-2">
            <button
              @click="onDelete(item.id, $event)"
              class="text-[10px] text-rose-500"
            >
              删除
            </button>
          </div>
        </li>
      </ul>

      <p v-if="wardrobe.error" class="mt-3 text-[15px] text-rose-600">{{ wardrobe.error }}</p>
    </div>

    <!-- FAB: dual entry (manual / photo) -->
    <div class="absolute right-6 bottom-20 flex flex-col items-end gap-2">
      <div v-if="fabOpen" class="flex flex-col items-end gap-2">
        <RouterLink
          :to="{ name: 'quick-add-clothing' }"
          @click="closeFab"
          class="px-4 py-2 rounded-full bg-white text-zinc-900 text-[15px] ring-1 ring-zinc-200 shadow"
        >
          📷 拍照录入
        </RouterLink>
        <RouterLink
          :to="{ name: 'add-clothing' }"
          @click="closeFab"
          class="px-4 py-2 rounded-full bg-white text-zinc-900 text-[15px] ring-1 ring-zinc-200 shadow"
        >
          ✍️ 手动录入
        </RouterLink>
      </div>
      <button
        @click="toggleFab"
        class="w-14 h-14 rounded-full bg-zinc-900 text-white text-2xl flex items-center justify-center shadow-lg"
        :aria-expanded="fabOpen"
      >
        {{ fabOpen ? "×" : "+" }}
      </button>
    </div>
  </PhoneFrame>
</template>