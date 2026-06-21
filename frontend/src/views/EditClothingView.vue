<script setup lang="ts">
/**
 * Edit an existing ClothingItem (issue 04).
 *
 * - Loads the item by id, pre-fills all text fields.
 * - "Save" PATCHes the fields. The PATCH path never touches the image.
 * - "更换图片" opens a file picker and POSTs to /clothing-items/{id}/image
 *   separately, so the item id (and any future WearRecord references) are
 *   preserved.
 */
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  useWardrobeStore,
  type ClothingCategory,
  type Season,
} from "@/stores/wardrobe";
import { formatLastWorn, isLongUnworn } from "@/utils/wear";
import PhoneFrame from "@/components/PhoneFrame.vue";

const route = useRoute();
const router = useRouter();
const wardrobe = useWardrobeStore();

const itemId = computed(() => String(route.params.id));
const imageUrl = ref<string | null>(null);
// Issue 11.3: keep the fetched item's last_worn_at so we can render the
// wear stat below the photo (issue 11.3 + user story 30). The list
// endpoint already populates the same field, but this view's source of
// truth is GET /clothing-items/{id} (single record).
const lastWornAt = ref<string | null>(null);

// Form fields
const name = ref("");
const category = ref<ClothingCategory>("top");
const colorPrimary = ref("白");
const colorSecondary = ref<string | null>(null);
const seasons = ref<Set<Season>>(new Set());
const thickness = ref<1 | 2 | 3>(2);
const tagsRaw = ref("");

const loading = ref(true);
const notFound = ref(false);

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

async function loadItem() {
  loading.value = true;
  notFound.value = false;
  const it = await wardrobe.getItem(itemId.value);
  if (!it) {
    notFound.value = true;
    loading.value = false;
    return;
  }
  imageUrl.value = it.image_url;
  lastWornAt.value = it.last_worn_at ?? null;
  name.value = it.name ?? "";
  category.value = it.category;
  colorPrimary.value = it.color_primary || "白";
  colorSecondary.value = it.color_secondary;
  seasons.value = new Set(it.seasons);
  thickness.value = (([1, 2, 3] as const).includes(it.thickness as 1 | 2 | 3)
    ? (it.thickness as 1 | 2 | 3)
    : 2);
  tagsRaw.value = (it.tags ?? []).join(", ");
  loading.value = false;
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
  () => !loading.value && !notFound.value && colorPrimary.value && seasons.value.size > 0,
);

// UX 审计 P3 优化 13:tag top-5 速选。从 wardrobe 里其他衣物聚合
// 已有 tag,展示前 5 个为可点击 chip,点击追加到输入框。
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
  const current = tagsRaw.value
    .split(/[,，;；\s]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (current.includes(tag)) return;
  tagsRaw.value = current.length === 0 ? tag : current.join(", ") + ", " + tag;
}

async function onPickImage(e: Event) {
  const target = e.target as HTMLInputElement;
  const f = target.files?.[0];
  if (!f) return;
  const updated = await wardrobe.swapImage(itemId.value, f);
  if (updated) {
    imageUrl.value = updated.image_url;
    // Issue 11.3: keep the wear stat in sync with the server copy.
    lastWornAt.value = updated.last_worn_at ?? null;
  }
  // Reset the input so picking the same file twice still triggers change.
  target.value = "";
}

async function onSave() {
  if (!canSubmit.value) return;
  const tags = tagsRaw.value
    .split(/[,，;；\s]+/)
    .map((t) => t.trim())
    .filter(Boolean);
  const updated = await wardrobe.updateItem(itemId.value, {
    name: name.value || undefined,
    category: category.value,
    color_primary: colorPrimary.value,
    color_secondary: colorSecondary.value || undefined,
    seasons: Array.from(seasons.value),
    tags,
    thickness: thickness.value,
  });
  if (updated) {
    // Issue 11.3: refresh the wear-stat ref before navigating away.
    lastWornAt.value = updated.last_worn_at ?? null;
    router.push({ name: "wardrobe" });
  }
}

async function onDelete() {
  if (!confirm("删除这件衣物?历史穿着记录会保留,但衣橱和推荐中不再出现。")) return;
  const ok = await wardrobe.deleteItem(itemId.value);
  if (ok) router.push({ name: "wardrobe" });
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">编辑衣物</h1>
      <span class="w-10"></span>
    </div>

    <div v-if="loading" class="flex-1 flex items-center justify-center text-[15px] text-zinc-400">
      加载中…
    </div>

    <div v-else-if="notFound" class="flex-1 flex flex-col items-center justify-center text-[15px] text-zinc-500">
      <p>衣物不存在或已删除</p>
      <button
        class="mt-4 px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
        @click="router.push({ name: 'wardrobe' })"
      >
        返回衣橱
      </button>
    </div>

    <template v-else>
      <div class="flex-1 overflow-y-auto px-5">
        <!-- Photo + replace -->
        <div class="mt-2 relative aspect-[3/4] w-full rounded-2xl overflow-hidden bg-zinc-100 ring-1 ring-zinc-200">
          <img
            v-if="imageUrl"
            :src="imageSrc(imageUrl)"
            class="w-full h-full object-cover"
            alt="预览"
          />
          <label
            class="absolute bottom-3 right-3 px-3 py-1.5 rounded-full bg-white/90 text-zinc-900 text-xs ring-1 ring-zinc-200 cursor-pointer"
          >
            更换图片
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              class="hidden"
              @change="onPickImage"
            />
          </label>
        </div>

        <!-- Issue 11.3 / user story 30: "上次穿:N 天前" + amber when
             unworn for 30+ days. We always render a row so the layout
             doesn't jump if the user starts wearing it. -->
        <div class="mt-2">
          <div
            :class="[
              'flex items-center gap-2 px-3 py-2 rounded-xl text-xs',
              isLongUnworn(lastWornAt)
                ? 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                : 'bg-zinc-50 text-zinc-600 ring-1 ring-zinc-200',
            ]"
          >
            <span>上次穿:{{ formatLastWorn(lastWornAt) }}</span>
            <span
              v-if="isLongUnworn(lastWornAt)"
              class="ml-auto text-[10px] text-amber-700"
            >
              久未穿
            </span>
          </div>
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

        <!-- Delete -->
        <button
          @click="onDelete"
          class="mt-6 w-full py-2.5 rounded-xl border border-rose-200 text-rose-600 text-[15px]"
        >
          删除这件衣物
        </button>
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
          @click="onSave"
          class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
                 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {{ wardrobe.loading ? "保存中…" : "保存" }}
        </button>
      </div>
    </template>
  </PhoneFrame>
</template>