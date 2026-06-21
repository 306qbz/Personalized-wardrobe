<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import {
  useWardrobeStore,
  type ClothingCategory,
  type Season,
} from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const wardrobe = useWardrobeStore();
const router = useRouter();

const file = ref<File | null>(null);
const previewUrl = ref<string | null>(null);
const name = ref("");
const category = ref<ClothingCategory>("top");
const colorPrimary = ref("白");
const colorSecondary = ref<string | null>(null);
const seasons = ref<Set<Season>>(new Set(["spring", "summer"]));
const thickness = ref<1 | 2 | 3>(1);
const tagsRaw = ref("");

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

// UX 审计 P2 优化 1:颜色 top-10 速选。挑日常衣物最常见的 10 种
// (无 modifier 的纯色),排在主色/辅色区顶部。剩下的 50 种折叠到
// "更多颜色" 后面,降低新用户的颜色选择门槛。
const TOP_COLORS: string[] = [
  "白", "黑", "灰", "米", "蓝", "深蓝", "红", "绿", "棕", "粉",
];
const MORE_COLORS: string[] = COLOR_PALETTE
  .map((c) => c.value)
  .filter((v) => !TOP_COLORS.includes(v));
const showMoreColors = ref(false);

function onFileChange(e: Event) {
  const target = e.target as HTMLInputElement;
  const f = target.files?.[0] ?? null;
  file.value = f;
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value);
  previewUrl.value = f ? URL.createObjectURL(f) : null;
}

function toggleSeason(s: Season) {
  if (seasons.value.has(s)) {
    seasons.value.delete(s);
  } else {
    seasons.value.add(s);
  }
  // Trigger reactivity
  seasons.value = new Set(seasons.value);
}

const canSubmit = computed(
  () => file.value !== null && colorPrimary.value && seasons.value.size > 0
);

// UX 审计 P2 优化 1:进度条 / 步骤条。
// 必填项:照片 / 主色 / 季节(都已有默认值,实际只会缺照片)。
// 这里算出还差哪些必填,渲染到提交按钮上方作为引导。
const missingRequired = computed(() => {
  const out: string[] = [];
  if (!file.value) out.push("照片");
  if (!colorPrimary.value) out.push("主色");
  if (seasons.value.size === 0) out.push("季节");
  return out;
});

// UX 审计 P3 优化 13:tag top-5 速选。把衣橱里所有出现过的 tag
// 按频率排序,展示前 5 个为可点击 chip,点击追加到输入框。
// 不带 autocomplete 也不带已有 tag 提示,长期用户会反复输同 tag。
const topTags = computed<Array<{ tag: string; count: number }>>(() => {
  const counts = new Map<string, number>();
  for (const it of wardrobe.items) {
    for (const t of it.tags) {
      counts.set(t, (counts.get(t) ?? 0) + 1);
    }
  }
  return Array.from(counts.entries())
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, 5)
    .map(([tag, count]) => ({ tag, count }));
});

function addTopTag(tag: string) {
  // 解析当前 input,避免重复追加。
  const current = tagsRaw.value
    .split(/[,，;；\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (current.includes(tag)) return;
  tagsRaw.value = current.length === 0 ? tag : current.join(", ") + ", " + tag;
}

async function onSubmit() {
  if (!file.value) return;
  const tags = tagsRaw.value
    .split(/[,，;；\s]+/)
    .map((t) => t.trim())
    .filter(Boolean);

  const created = await wardrobe.createItem({
    file: file.value,
    name: name.value || undefined,
    category: category.value,
    color_primary: colorPrimary.value,
    color_secondary: colorSecondary.value || undefined,
    seasons: Array.from(seasons.value),
    tags,
    thickness: thickness.value,
  });
  if (created) router.push({ name: "wardrobe" });
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">录入衣物</h1>
      <span class="w-10"></span>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <!-- Photo -->
      <label class="block mt-2 aspect-[3/4] w-full rounded-2xl overflow-hidden bg-zinc-100 ring-1 ring-zinc-200 cursor-pointer">
        <input type="file" accept="image/jpeg,image/png,image/webp" class="hidden" @change="onFileChange" />
        <img v-if="previewUrl" :src="previewUrl" class="w-full h-full object-cover" alt="预览" />
        <div v-else class="w-full h-full flex flex-col items-center justify-center text-zinc-400 text-[15px]">
          <div class="text-3xl">📷</div>
          <div class="mt-2">点击拍照或选择图片</div>
        </div>
      </label>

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

      <!-- Primary color — UX 审计 P2 优化 1:top-10 速选 + 折叠"更多颜色" -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">主色</span>
        <div class="mt-2 flex flex-wrap gap-1.5">
          <button
            v-for="c in TOP_COLORS"
            :key="'p-top-' + c"
            @click="colorPrimary = c"
            :class="[
              'w-9 h-7 rounded text-[10px] border',
              colorPrimary === c
                ? 'ring-2 ring-amber-500 border-amber-200 bg-amber-50 text-amber-800'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ c }}
          </button>
          <button
            type="button"
            @click="showMoreColors = !showMoreColors"
            class="px-2 h-7 rounded text-[10px] border bg-zinc-50 text-zinc-600 border-zinc-200"
          >
            {{ showMoreColors ? "收起" : "更多颜色" }}
          </button>
        </div>
        <div v-if="showMoreColors" class="mt-2 flex flex-wrap gap-1.5 max-h-32 overflow-y-auto">
          <button
            v-for="c in MORE_COLORS"
            :key="'p-more-' + c"
            @click="colorPrimary = c"
            :class="[
              'w-9 h-7 rounded text-[10px] border',
              colorPrimary === c
                ? 'ring-2 ring-amber-500 border-amber-200 bg-amber-50 text-amber-800'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ c }}
          </button>
        </div>
      </div>

      <!-- Secondary color — top-10 速选 + 折叠"更多颜色" -->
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
            v-for="c in TOP_COLORS"
            :key="'s-top-' + c"
            @click="colorSecondary = c"
            :class="[
              'w-9 h-7 rounded text-[10px] border',
              colorSecondary === c
                ? 'ring-2 ring-amber-500 border-amber-200 bg-amber-50 text-amber-800'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ c }}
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
        <!-- UX 审计 P3 优化 13:已有 tag top-5 速选,点击追加。 -->
        <div
          v-if="topTags.length > 0"
          class="mt-2 flex flex-wrap gap-1.5"
        >
          <span class="text-[10px] text-zinc-400 self-center mr-1">常用:</span>
          <button
            v-for="t in topTags"
            :key="t.tag"
            type="button"
            @click="addTopTag(t.tag)"
            class="px-2 py-0.5 rounded-full bg-zinc-50 text-zinc-700 text-[10px] ring-1 ring-zinc-200"
          >
            {{ t.tag }} <span class="text-zinc-400">·{{ t.count }}</span>
          </button>
        </div>
      </label>

      <p v-if="wardrobe.error" class="mt-3 text-[15px] text-rose-600">{{ wardrobe.error }}</p>
    </div>

    <div class="px-5 pb-6 pt-3 flex flex-col gap-2 border-t border-zinc-100">
      <!-- UX 审计 P2 优化 1:进度条 / 步骤条,告诉用户还差几项必填。-->
      <p
        v-if="missingRequired.length > 0"
        class="text-[11px] text-amber-700 text-center"
      >
        还差 {{ missingRequired.length }} 项必填:{{ missingRequired.join(" / ") }}
      </p>
      <p v-else class="text-[11px] text-emerald-700 text-center">可保存</p>
      <div class="flex gap-3">
        <button
          class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-[15px]"
          @click="router.back()"
        >
          取消
        </button>
        <button
          :disabled="!canSubmit || wardrobe.loading"
          @click="onSubmit"
          class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
                 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {{ wardrobe.loading ? "录入中…" : "确认录入" }}
        </button>
      </div>
    </div>
  </PhoneFrame>
</template>
