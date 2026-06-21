<script setup lang="ts">
/**
 * CV-suggestion confirmation screen (issue 03).
 *
 * Loads the item created by /quick, polls briefly while the background CV
 * task runs, then shows the suggestions as default form values. The user
 * can override any field; on submit we PATCH /clothing-items/{id}/confirm,
 * which also flips `status` from `pending` to `confirmed`.
 */
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  useWardrobeStore,
  type ClothingCategory,
  type Season,
} from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const route = useRoute();
const router = useRouter();
const wardrobe = useWardrobeStore();

type CvStatus = "loading" | "running" | "done" | "failed";

const itemId = computed(() => String(route.params.id));
const cvStatus = ref<CvStatus>("loading");
const cvError = ref<string | null>(null);

// Form fields — initialized once the item (and ideally the CV result) loads.
const name = ref("");
const category = ref<ClothingCategory>("top");
const colorPrimary = ref("白");
const colorSecondary = ref<string | null>(null);
const seasons = ref<Set<Season>>(new Set(["spring", "summer"]));
const thickness = ref<1 | 2 | 3>(2);
const tagsRaw = ref("");

const imageUrl = ref<string | null>(null);

const CATEGORIES: { value: ClothingCategory; label: string }[] = [
  { value: "top", label: "上装" },
  { value: "bottom", label: "下装" },
  { value: "outer", label: "外套" },
  { value: "shoe", label: "鞋" },
  { value: "bag", label: "包" },
  { value: "accessory", label: "配饰" },
];

const COLOR_BASES = ["白", "黑", "灰", "米", "棕", "红", "橙", "黄", "绿", "蓝", "紫", "粉"];
const COLOR_MODIFIERS = ["", "深", "浅", "亮", "暗"];

const SEASONS: { value: Season; label: string }[] = [
  { value: "spring", label: "春" },
  { value: "summer", label: "夏" },
  { value: "autumn", label: "秋" },
  { value: "winter", label: "冬" },
];

const COLOR_PALETTE: { label: string; value: string }[] = (() => {
  const out: { label: string; value: string }[] = [];
  for (const base of COLOR_BASES) {
    for (const mod of COLOR_MODIFIERS) {
      const value = mod + base;
      out.push({ label: value, value });
    }
  }
  return out;
})();

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";
function imageSrc(url: string | null): string {
  if (!url) return "";
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

function applyItemToForm(it: {
  name: string | null;
  category: ClothingCategory;
  color_primary: string;
  color_secondary: string | null;
  seasons: Season[];
  thickness: number;
  tags: string[];
}) {
  name.value = it.name ?? "";
  category.value = it.category;
  // If CV didn't fill color (or the placeholder leaked through), default
  // to white — the user will correct it on this screen anyway.
  colorPrimary.value = it.color_primary || "白";
  colorSecondary.value = it.color_secondary;
  seasons.value = new Set(
    it.seasons.length ? it.seasons : (["spring", "summer"] as Season[]),
  );
  thickness.value = (([1, 2, 3] as const).includes(it.thickness as 1 | 2 | 3)
    ? (it.thickness as 1 | 2 | 3)
    : 2);
  tagsRaw.value = (it.tags ?? []).join(", ");
}

async function pollCvUntilDone(): Promise<void> {
  // The server caps CV at 5s, so we poll for up to ~6.5s.
  const deadline = Date.now() + 6500;
  while (Date.now() < deadline) {
    await new Promise((r) => setTimeout(r, 250));
    const fresh = await wardrobe.getItem(itemId.value);
    if (!fresh) continue;
    if (fresh.cv_raw_response !== null) {
      applyItemToForm(fresh);
      if ("error" in fresh.cv_raw_response) {
        cvStatus.value = "failed";
        cvError.value = String(fresh.cv_raw_response.error);
      } else {
        cvStatus.value = "done";
      }
      return;
    }
  }
  // Timed out — fall back to manual entry with the placeholder defaults.
  cvStatus.value = "failed";
  cvError.value = "识别超时,请手动填写";
}

async function loadItem(): Promise<void> {
  const it = await wardrobe.getItem(itemId.value);
  if (!it) {
    cvStatus.value = "failed";
    cvError.value = wardrobe.error ?? "衣物不存在";
    return;
  }
  imageUrl.value = it.image_url;
  applyItemToForm(it);
  if (it.cv_raw_response === null && it.status === "pending") {
    cvStatus.value = "running";
    await pollCvUntilDone();
  } else if (it.cv_raw_response && "error" in it.cv_raw_response) {
    cvStatus.value = "failed";
    cvError.value = String(it.cv_raw_response.error);
  } else {
    cvStatus.value = "done";
  }
}

onMounted(loadItem);

function toggleSeason(s: Season) {
  if (seasons.value.has(s)) {
    seasons.value.delete(s);
  } else {
    seasons.value.add(s);
  }
  seasons.value = new Set(seasons.value);
}

const canSubmit = computed(
  () =>
    cvStatus.value !== "loading" &&
    colorPrimary.value &&
    seasons.value.size > 0,
);

async function onConfirm() {
  if (!canSubmit.value) return;
  const tags = tagsRaw.value
    .split(/[,，;；\s]+/)
    .map((t) => t.trim())
    .filter(Boolean);
  const result = await wardrobe.confirmItem(itemId.value, {
    name: name.value || undefined,
    category: category.value,
    color_primary: colorPrimary.value,
    color_secondary: colorSecondary.value || undefined,
    seasons: Array.from(seasons.value),
    tags,
    thickness: thickness.value,
  });
  if (result) router.push({ name: "wardrobe" });
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">确认录入</h1>
      <span class="w-10"></span>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <!-- Photo + CV status -->
      <div class="mt-2 aspect-[3/4] w-full rounded-2xl overflow-hidden bg-zinc-100 ring-1 ring-zinc-200">
        <img
          v-if="imageUrl"
          :src="imageSrc(imageUrl)"
          class="w-full h-full object-cover"
          alt="预览"
        />
      </div>

      <div
        v-if="cvStatus === 'loading'"
        class="mt-3 p-3 rounded-xl bg-zinc-100 text-zinc-600 text-xs"
      >
        加载中…
      </div>
      <div
        v-else-if="cvStatus === 'running'"
        class="mt-3 p-3 rounded-xl bg-amber-50 text-amber-800 text-xs ring-1 ring-amber-200"
      >
        正在识别类别 / 颜色 / 季节 / 厚度…
      </div>
      <div
        v-else-if="cvStatus === 'failed'"
        class="mt-3 p-3 rounded-xl bg-rose-50 text-rose-700 text-xs ring-1 ring-rose-200"
      >
        {{ cvError || "未能识别,请手动填写" }}
      </div>
      <div
        v-else
        class="mt-3 p-3 rounded-xl bg-emerald-50 text-emerald-700 text-xs ring-1 ring-emerald-200"
      >
        已识别,请确认或修改。
      </div>

      <!-- Name -->
      <label class="block mt-4">
        <span class="text-xs text-zinc-500">名称(可选)</span>
        <input
          v-model="name"
          type="text"
          maxlength="120"
          class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px]"
          placeholder="给这件衣服起个名字"
        />
      </label>

      <!-- Category -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">类别</span>
        <div class="mt-2 flex flex-wrap gap-2">
          <button
            v-for="c in CATEGORIES"
            :key="c.value"
            @click="category = c.value"
            :class="[
              'px-3 py-1.5 rounded-full text-[15px] border',
              category === c.value
                ? 'bg-zinc-900 text-white border-zinc-900'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ c.label }}
          </button>
        </div>
      </div>

      <!-- Primary color -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">主色</span>
        <div class="mt-2 flex flex-wrap gap-1.5 max-h-32 overflow-y-auto">
          <button
            v-for="c in COLOR_PALETTE"
            :key="'p-' + c.value"
            @click="colorPrimary = c.value"
            :class="[
              'w-9 h-7 rounded text-[10px] border',
              colorPrimary === c.value
                ? 'ring-2 ring-amber-500 border-amber-200 bg-amber-50 text-amber-800'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ c.value }}
          </button>
        </div>
      </div>

      <!-- Secondary color -->
      <div class="mt-3">
        <span class="text-xs text-zinc-500">辅色(可选)</span>
        <div class="mt-2 flex flex-wrap gap-1.5">
          <button
            @click="colorSecondary = null"
            :class="[
              'px-2 py-1 rounded text-[10px] border',
              colorSecondary === null
                ? 'bg-zinc-900 text-white border-zinc-900'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            无
          </button>
          <button
            v-for="c in COLOR_PALETTE"
            :key="'s-' + c.value"
            @click="colorSecondary = c.value"
            :class="[
              'w-9 h-7 rounded text-[10px] border',
              colorSecondary === c.value
                ? 'ring-2 ring-amber-500 border-amber-200 bg-amber-50 text-amber-800'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ c.value }}
          </button>
        </div>
      </div>

      <!-- Seasons (multi) -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">季节(可多选)</span>
        <div class="mt-2 flex gap-2">
          <button
            v-for="s in SEASONS"
            :key="s.value"
            @click="toggleSeason(s.value)"
            :class="[
              'px-3 py-1.5 rounded-full text-[15px] border',
              seasons.has(s.value)
                ? 'bg-amber-50 text-amber-800 border-amber-200'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ s.label }}
          </button>
        </div>
      </div>

      <!-- Thickness -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">厚度</span>
        <div class="mt-2 flex gap-2">
          <button
            v-for="t in [1, 2, 3] as const"
            :key="t"
            @click="thickness = t"
            :class="[
              'flex-1 py-1.5 rounded-lg text-[15px] border',
              thickness === t
                ? 'bg-amber-50 text-amber-800 border-amber-300'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ t === 1 ? "薄" : t === 2 ? "中" : "厚" }}
          </button>
        </div>
      </div>

      <!-- Tags -->
      <label class="block mt-4">
        <span class="text-xs text-zinc-500">Tag(逗号分隔,可选)</span>
        <input
          v-model="tagsRaw"
          type="text"
          class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px]"
          placeholder="例: 休闲 · 约会"
        />
      </label>

      <p v-if="wardrobe.error" class="mt-3 text-[15px] text-rose-600">{{ wardrobe.error }}</p>
    </div>

    <div class="px-5 pb-6 pt-3 flex gap-3 border-t border-zinc-100">
      <button
        class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-[15px]"
        @click="router.back()"
      >
        取消
      </button>
      <button
        :disabled="!canSubmit || wardrobe.loading"
        @click="onConfirm"
        class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
               disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {{ wardrobe.loading ? "提交中…" : "确认录入" }}
      </button>
    </div>
  </PhoneFrame>
</template>