<script setup lang="ts">
/**
 * RecommendView (issue 07): the "今天穿什么" loop.
 *
 *   1. Pick an Occasion (5 fixed + custom from the user's existing outfits).
 *   2. Pick a Weather Band (5 chips, default = 适中).
 *   3. Confirm the Season (auto-filled with the current calendar season;
 *      the user can override per ADR-0003 — season stays explicit).
 *   4. Pick a Date (default today, not in the future).
 *   5. Tap "推荐" → POST /recommendations → list of Top-K candidates.
 *   6. Tap "采用此搭配" on a candidate → confirm dialog →
 *      POST /recommendations/adopt → /wear/history.
 *
 *   Empty states:
 *   - `insufficient_wardrobe=true` → the wardrobe is missing one of
 *     top/bottom/shoe; show the missing categories and a link to
 *     "录入衣物".
 *   - `candidates=[]` but `insufficient_wardrobe=false` → no eligible
 *     combination (e.g. all eligible items are very-recently worn);
 *     show a softer "试试别的组合" hint.
 */
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useOutfitStore } from "@/stores/outfit";
import {
  useRecommendationStore,
  type Location,
  type RecommendCandidate,
  type WeatherBand,
} from "@/stores/recommendation";
import { useWardrobeStore, type Season, type ClothingCategory } from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const router = useRouter();
const outfitStore = useOutfitStore();
const recStore = useRecommendationStore();
const wardrobeStore = useWardrobeStore();

// ---------- form state ----------

const selectedOccasion = ref<string>("");
const selectedBand = ref<WeatherBand>("mild");
const selectedSeason = ref<Season>(currentSeason());
const dateInput = ref<string>(todayISO());
const confirming = ref<RecommendCandidate | null>(null);

// ---------- geolocation (issue 09) ----------
//
// We mirror the backend's "auto vs manual" precedence on the client:
//   - useMyLocation=true  → send `location`, drop `weather_band`. The
//                            backend derives a band from the provider.
//   - useMyLocation=false → send `weather_band` as before.
//
// `geoStatus` reflects the live state of the request, not the result —
// the resolved band lives in `recStore.lastResult.weather_band` after
// the recommend call lands.
const useMyLocation = ref(false);
const geoStatus = ref<"idle" | "locating" | "ok" | "error">("idle");
const geoError = ref<string | null>(null);
const resolvedLocation = ref<Location | null>(null);

const FIXED_OCCASIONS: Array<{ value: string; label: string }> = [
  { value: "上班", label: "上班" },
  { value: "休闲", label: "休闲" },
  { value: "正式", label: "正式" },
  { value: "运动", label: "运动" },
  { value: "约会", label: "约会" },
];

const BANDS: Array<{ value: WeatherBand; label: string }> = [
  { value: "hot", label: "热" },
  { value: "warm", label: "暖" },
  { value: "mild", label: "适中" },
  { value: "cold", label: "冷" },
  { value: "freezing", label: "严寒" },
];

const SEASONS: Array<{ value: Season; label: string }> = [
  { value: "spring", label: "春" },
  { value: "summer", label: "夏" },
  { value: "autumn", label: "秋" },
  { value: "winter", label: "冬" },
];

const CATEGORY_LABELS: Record<string, string> = {
  top: "上装",
  bottom: "下装",
  outer: "外套",
  shoe: "鞋",
  bag: "包",
  accessory: "配饰",
};

onMounted(async () => {
  // We need the user's existing occasions so the chip list shows
  // "我的场合" custom values alongside the 5 fixed ones. The wardrobe
  // fetch is also used by the adopt button (image lookup) and the
  // empty state (insufficient_wardrobe links to /wardrobe/add).
  await Promise.all([
    outfitStore.fetchMyOccasions(),
    wardrobeStore.fetchItems({ status: "confirmed" }),
  ]);
  // Default to the first fixed occasion if the user hasn't picked one.
  if (!selectedOccasion.value) selectedOccasion.value = "休闲";
});

function todayISO(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function currentSeason(): Season {
  const m = new Date().getMonth() + 1;
  if (m >= 3 && m <= 5) return "spring";
  if (m >= 6 && m <= 8) return "summer";
  if (m >= 9 && m <= 11) return "autumn";
  return "winter";
}

const allOccasions = computed(() => {
  const fixed = FIXED_OCCASIONS;
  const custom = outfitStore.myOccasions.custom.map((c) => ({
    value: c,
    label: c,
  }));
  return { fixed, custom };
});

const canRecommend = computed(
  () =>
    !!selectedOccasion.value &&
    !!selectedSeason.value &&
    !!dateInput.value &&
    !recStore.loading &&
    hasEnoughForRecommend.value &&
    (useMyLocation.value ? geoStatus.value === "ok" : !!selectedBand.value),
);

// UX 审计 P1 优化 5:推荐按钮前置校验。
// 后端会因缺 top/bottom/shoe 之一返回 insufficient_wardrobe,
// 不如在前端提早看到。前端已 fetch 过 wardrobe.items,
// 直接按 required categories 检查是否每类至少 1 件,避免点完按钮
// 等 0.5s 才看到"还差 X/Y/Z"。
const REQUIRED_CATEGORIES: Array<{ value: ClothingCategory; label: string }> = [
  { value: "top", label: "上装" },
  { value: "bottom", label: "下装" },
  { value: "shoe", label: "鞋" },
];

const presentCategories = computed(() => {
  return new Set<ClothingCategory>(wardrobeStore.items.map((i) => i.category));
});

const missingRequired = computed(() => {
  return REQUIRED_CATEGORIES.filter((c) => !presentCategories.value.has(c.value));
});

const hasEnoughForRecommend = computed(() => missingRequired.value.length === 0);

const BAND_LABELS: Record<WeatherBand, string> = {
  hot: "热",
  warm: "暖",
  mild: "适中",
  cold: "冷",
  freezing: "严寒",
};

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000";
function imageSrc(url: string): string {
  if (!url) return "";
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

function thumbFor(cand: RecommendCandidate) {
  return cand.items.slice(0, 4).map((it) => imageSrc(it.image_url));
}

function moreCount(cand: RecommendCandidate): number {
  return Math.max(0, cand.items.length - 4);
}

function breakdownLabel(cand: RecommendCandidate): string {
  const parts: string[] = [];
  if (cand.breakdown._notes) parts.push(String(cand.breakdown._notes));
  return parts.join(" · ");
}

function missingLabels(values: string[]): string {
  return values.map((v) => CATEGORY_LABELS[v] ?? v).join(" / ");
}

async function onRecommend() {
  if (!canRecommend.value) return;
  await recStore.recommend({
    occasion: selectedOccasion.value,
    // Location mode: send coords, drop the manual band — the backend
    // resolves a band from the temperature. Manual mode: send the
    // picked band, no coords.
    weather_band: useMyLocation.value ? undefined : selectedBand.value,
    location: useMyLocation.value ? resolvedLocation.value ?? undefined : undefined,
    season: selectedSeason.value,
    target_date: dateInput.value,
  });
}

function toggleLocationMode() {
  if (useMyLocation.value) {
    // Switching back to manual — clear any geolocation state.
    useMyLocation.value = false;
    geoStatus.value = "idle";
    geoError.value = null;
    resolvedLocation.value = null;
    return;
  }
  // Turn it on — immediately ask for coords. The button itself shows
  // a "locating" state, and the recommend button stays disabled until
  // we either resolve or fail.
  useMyLocation.value = true;
  geoError.value = null;
  requestGeolocation();
}

function requestGeolocation() {
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    geoStatus.value = "error";
    geoError.value = "当前浏览器不支持定位";
    useMyLocation.value = false;
    return;
  }
  geoStatus.value = "locating";
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      resolvedLocation.value = {
        lat: pos.coords.latitude,
        lon: pos.coords.longitude,
      };
      geoStatus.value = "ok";
      geoError.value = null;
    },
    (err) => {
      // We intentionally don't surface the raw PERMISSION_DENIED /
      // POSITION_UNAVAILABLE code — to the user it's all the same
      // "couldn't get your location, please pick manually". The code
      // is logged to the console for debugging only.
      console.warn("geolocation failed", err.code, err.message);
      geoStatus.value = "error";
      geoError.value = "未能获取位置,请手动选择天气";
      useMyLocation.value = false;
      resolvedLocation.value = null;
    },
    { enableHighAccuracy: false, timeout: 5000, maximumAge: 10 * 60 * 1000 },
  );
}

function startAdopt(c: RecommendCandidate) {
  confirming.value = c;
}

function openDetail(c: RecommendCandidate) {
  recStore.setSelectedCandidate(c);
  router.push({ name: "recommend-candidate" });
}

function cancelAdopt() {
  confirming.value = null;
}

async function confirmAdopt() {
  const c = confirming.value;
  if (!c) return;
  const res = await recStore.adopt({
    item_ids: c.items.map((i) => i.id),
    target_date: dateInput.value,
  });
  confirming.value = null;
  if (res) {
    router.push({ name: "wear-history" });
  }
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">返回</button>
      <h1 class="text-base font-semibold flex-1 text-center">今天穿什么</h1>
      <span class="w-8" />
    </div>

    <div class="flex-1 overflow-y-auto px-5 pb-6">
      <!-- UX 审计 P1 优化 5:衣橱缺 required 类别时,顶部显示警告条
           + 推荐按钮 disabled。避免点了按钮 0.5s 后才发现"还差 X/Y/Z"。 -->
      <div
        v-if="missingRequired.length > 0"
        class="mt-2 p-3 rounded-2xl bg-amber-50 ring-1 ring-amber-200"
      >
        <p class="text-xs text-amber-900">
          衣橱里还差
          <span class="font-semibold">
            {{ missingRequired.map((m) => m.label).join(" / ") }}
          </span>
          ,先录入再推荐。
        </p>
        <RouterLink
          :to="{ name: 'add-clothing' }"
          class="mt-1.5 inline-block text-xs text-amber-700 underline"
        >
          去录入衣物 →
        </RouterLink>
      </div>

      <!-- Occasion -->
      <div class="mt-2">
        <p class="text-xs text-zinc-500">场合</p>
        <div class="mt-2 flex flex-wrap gap-2">
          <button
            v-for="o in allOccasions.fixed"
            :key="o.value"
            type="button"
            @click="selectedOccasion = o.value"
            :class="[
              'px-3 py-1.5 rounded-full text-xs ring-1',
              selectedOccasion === o.value
                ? 'bg-zinc-900 text-white ring-zinc-900'
                : 'bg-white text-zinc-700 ring-zinc-200',
            ]"
          >
            {{ o.label }}
          </button>
          <button
            v-for="o in allOccasions.custom"
            :key="`c-${o.value}`"
            type="button"
            @click="selectedOccasion = o.value"
            :class="[
              'px-3 py-1.5 rounded-full text-xs ring-1',
              selectedOccasion === o.value
                ? 'bg-amber-500 text-white ring-amber-500'
                : 'bg-amber-50 text-amber-800 ring-amber-200',
            ]"
          >
            {{ o.label }}
          </button>
        </div>
      </div>

      <!-- Weather band -->
      <div class="mt-4">
        <div class="flex items-center justify-between">
          <p class="text-xs text-zinc-500">天气</p>
          <button
            type="button"
            @click="toggleLocationMode"
            :class="[
              'inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] ring-1',
              useMyLocation
                ? 'bg-sky-500 text-white ring-sky-500'
                : 'bg-white text-sky-700 ring-sky-200',
              geoStatus === 'locating' ? 'opacity-70 cursor-wait' : '',
            ]"
          >
            <span aria-hidden="true">📍</span>
            <span v-if="geoStatus === 'locating'">定位中…</span>
            <span v-else-if="useMyLocation && geoStatus === 'ok'">
              已开启实时天气
            </span>
            <span v-else>使用我的位置</span>
          </button>
        </div>
        <div
          class="mt-2 flex flex-wrap gap-2"
          :class="useMyLocation ? 'opacity-50 pointer-events-none' : ''"
          :aria-disabled="useMyLocation"
        >
          <button
            v-for="b in BANDS"
            :key="b.value"
            type="button"
            @click="selectedBand = b.value"
            :class="[
              'px-3 py-1.5 rounded-full text-xs ring-1',
              selectedBand === b.value
                ? 'bg-zinc-900 text-white ring-zinc-900'
                : 'bg-white text-zinc-700 ring-zinc-200',
            ]"
          >
            {{ b.label }}
          </button>
        </div>
        <p v-if="geoError" class="mt-1.5 text-[11px] text-rose-600">
          {{ geoError }}
        </p>
        <p
          v-else-if="useMyLocation && geoStatus === 'ok'"
          class="mt-1.5 text-[11px] text-sky-700"
        >
          已定位,推荐时将根据实时温度自动选择天气档位。
        </p>
      </div>

      <!-- Season -->
      <div class="mt-4">
        <p class="text-xs text-zinc-500">季节</p>
        <div class="mt-2 flex flex-wrap gap-2">
          <button
            v-for="s in SEASONS"
            :key="s.value"
            type="button"
            @click="selectedSeason = s.value"
            :class="[
              'px-3 py-1.5 rounded-full text-xs ring-1',
              selectedSeason === s.value
                ? 'bg-zinc-900 text-white ring-zinc-900'
                : 'bg-white text-zinc-700 ring-zinc-200',
            ]"
          >
            {{ s.label }}
          </button>
        </div>
      </div>

      <!-- Date -->
      <label class="block mt-4">
        <span class="text-xs text-zinc-500">日期</span>
        <input
          v-model="dateInput"
          type="date"
          :max="todayISO()"
          class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px]"
        />
      </label>

      <!-- Recommend button -->
      <button
        :disabled="!canRecommend"
        @click="onRecommend"
        class="mt-4 w-full py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
               disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {{ recStore.loading ? "推荐中…" : "推荐" }}
      </button>

      <p v-if="recStore.error" class="mt-3 text-[15px] text-rose-600">
        {{ recStore.error }}
      </p>

      <!-- Results -->
      <div v-if="recStore.lastResult" class="mt-6">
        <div class="mb-3 flex items-center gap-2 text-[11px] text-zinc-500">
          <span class="px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-700">
            天气: {{ BAND_LABELS[recStore.lastResult.weather_band] ?? recStore.lastResult.weather_band }}
          </span>
          <span
            :class="[
              'px-2 py-0.5 rounded-full text-[10px] ring-1',
              recStore.lastResult.weather_source === 'auto'
                ? 'bg-sky-50 text-sky-700 ring-sky-200'
                : 'bg-zinc-50 text-zinc-600 ring-zinc-200',
            ]"
          >
            {{ recStore.lastResult.weather_source === 'auto' ? '实时' : '手动' }}
          </span>
          <span class="px-2 py-0.5 rounded-full bg-zinc-100 text-zinc-700">
            {{ SEASONS.find(s => s.value === recStore.lastResult?.season)?.label ?? recStore.lastResult.season }}
          </span>
        </div>
        <div
          v-if="recStore.lastResult.insufficient_wardrobe"
          class="p-4 rounded-2xl bg-amber-50 ring-1 ring-amber-200"
        >
          <p class="text-[15px] text-amber-900">
            衣橱里还差
            <span class="font-semibold">
              {{ missingLabels(recStore.lastResult.missing_categories) }}
            </span>
            ,先录入再推荐。
          </p>
          <RouterLink
            :to="{ name: 'add-clothing' }"
            class="mt-2 inline-block text-xs text-amber-700 underline"
          >
            去录入衣物 →
          </RouterLink>
        </div>

        <!-- UX audit B1: the user has items in all required
             categories, but every one is too thin for the current
             weather band. Previously this surfaced as
             `insufficient_wardrobe=true` with the misleading
             "衣橱里还差 X / Y / Z" message — the user would
             delete items thinking they didn't have them. Two
             remedies: switch to a warmer band (handled by the
             chip group above), or add an outer layer. -->
        <div
          v-else-if="recStore.lastResult.wardrobe_too_light"
          class="p-4 rounded-2xl bg-sky-50 ring-1 ring-sky-200"
        >
          <p class="text-[15px] text-sky-900">
            衣橱里的衣物偏薄,在
            <span class="font-semibold">
              {{ BAND_LABELS[recStore.lastResult.weather_band] ?? recStore.lastResult.weather_band }}
            </span>
            天气下不适合推荐。
          </p>
          <p class="mt-2 text-xs text-sky-800">
            试试把天气改成
            <button
              type="button"
              @click="selectedBand = 'hot'"
              class="underline font-medium"
              :disabled="useMyLocation"
            >热</button>
            或
            <button
              type="button"
              @click="selectedBand = 'warm'"
              class="underline font-medium"
              :disabled="useMyLocation"
            >暖</button>
            ,也可以
            <RouterLink
              :to="{ name: 'add-clothing' }"
              class="underline font-medium"
            >加件外套</RouterLink>。
          </p>
        </div>

        <div
          v-else-if="recStore.lastResult.candidates.length === 0"
          class="p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200 text-center"
        >
          <p class="text-[15px] text-zinc-500">
            暂时没有合适的搭配,试试别的组合。
          </p>
        </div>

        <ul v-else class="flex flex-col gap-3">
          <li
            v-for="(c, idx) in recStore.lastResult.candidates"
            :key="c.id"
            class="rounded-2xl overflow-hidden bg-white ring-1 ring-zinc-200"
          >
            <!-- 2x2 thumb grid — clicking the card body opens the
                 score-explanation detail view (issue 08). -->
            <button
              type="button"
              @click="openDetail(c)"
              class="block w-full text-left"
            >
              <div class="relative grid grid-cols-2 gap-px bg-zinc-200 aspect-square">
                <div
                  v-for="(src, i) in thumbFor(c)"
                  :key="i"
                  class="bg-zinc-100 ring-1 ring-inset ring-zinc-200/40 overflow-hidden"
                >
                  <img
                    v-if="src"
                    :src="src"
                    :alt="c.items[i]?.name ?? '衣物'"
                    class="w-full h-full object-cover"
                  />
                </div>
                <div
                  v-if="moreCount(c) > 0"
                  class="absolute right-2 top-2 px-2 py-0.5 rounded-full bg-black/60 text-white text-[10px]"
                >
                  +{{ moreCount(c) }}
                </div>
                <div
                  class="absolute left-2 top-2 px-2 py-0.5 rounded-full bg-amber-500 text-white text-[10px]"
                >
                  #{{ idx + 1 }} · 得分 {{ c.score.toFixed(1) }}
                </div>
              </div>
              <div class="p-3">
                <p class="text-[10px] text-zinc-400 truncate">
                  {{ breakdownLabel(c) }}
                </p>
                <ul class="mt-1 flex flex-wrap gap-1">
                  <li
                    v-for="it in c.items"
                    :key="it.id"
                    class="px-2 py-0.5 rounded-full bg-zinc-100 text-[10px] text-zinc-700"
                  >
                    {{ it.name || CATEGORY_LABELS[it.category] || it.category }}
                  </li>
                </ul>
                <p class="mt-2 text-[10px] text-zinc-400 text-right">
                  查看得分 →
                </p>
              </div>
            </button>
            <div class="px-3 pb-3">
              <button
                @click="startAdopt(c)"
                class="w-full py-2 rounded-xl bg-zinc-900 text-white text-xs font-medium"
              >
                采用此搭配
              </button>
            </div>
          </li>
        </ul>
      </div>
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
          将创建一个名为「推荐于 {{ dateInput }}」的搭配,并标记 {{ dateInput }} 的穿着。
        </p>
        <div class="mt-3 grid grid-cols-2 gap-2">
          <div
            v-for="(it, i) in confirming.items.slice(0, 4)"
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
