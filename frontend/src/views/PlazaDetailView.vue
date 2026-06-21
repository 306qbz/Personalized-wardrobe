<script setup lang="ts">
/**
 * PlazaDetailView (issue 13.2) — single plaza outfit + copy flow.
 *
 * Three render states: loading / 404 (private or soft-deleted) / detail.
 * The copy button is the only state-changing action; on success we
 * toast + push to /wardrobe. Common failure details from the backend
 * are translated to Chinese user copy (see `onCopy`).
 */
import { onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { usePlazaStore, type PlazaOutfitDetail } from "@/stores/plaza";
import { useToastStore } from "@/stores/toast";
import { formatRelativeFromNow } from "@/utils/wear";
import PhoneFrame from "@/components/PhoneFrame.vue";

const route = useRoute();
const router = useRouter();
const plazaStore = usePlazaStore();
const toastStore = useToastStore();

const detail = ref<PlazaOutfitDetail | null>(null);
const loading = ref(false);
const notFound = ref(false);
const copying = ref(false);

const CATEGORY_LABELS: Record<string, string> = {
  top: "上衣",
  bottom: "下装",
  outer: "外套",
  shoe: "鞋子",
  bag: "包",
  accessory: "配饰",
};

const SEASON_LABELS: Record<string, string> = {
  spring: "春",
  summer: "夏",
  autumn: "秋",
  winter: "冬",
};

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000";
function imageSrc(url: string): string {
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

async function load() {
  const id = route.params.id as string;
  loading.value = true;
  notFound.value = false;
  detail.value = null;
  const d = await plazaStore.fetchPlazaOutfit(id);
  if (d === null) {
    // 404 from the backend ("outfit not public") returns null in the
    // store — render a 404 panel. Network errors also return null;
    // the user can back-button out and retry.
    notFound.value = true;
  } else {
    detail.value = d;
  }
  loading.value = false;
}

onMounted(load);
// Re-fetch on id change so the back-button + deep-link both work.
watch(() => route.params.id, load);

async function onCopy() {
  if (copying.value) return;
  const id = route.params.id as string;
  copying.value = true;
  try {
    const result = await plazaStore.copyPlazaOutfit(id);
    if (result) {
      const n = result.new_item_ids.length;
      toastStore.show(`已复制 ${n} 件到你的衣橱`, "success");
      router.push({ name: "wardrobe" });
      return;
    }
    // Failure: translate the captured store error into user copy. The
    // backend uses a small closed set of detail strings (see
    // app/routers/plaza.py module docstring) so the mapping below
    // covers the common cases; anything else falls through to the
    // raw detail.
    const raw = plazaStore.error ?? "复制失败";
    const translated =
      raw === "outfit not public" || raw === "outfit not found"
        ? "搭配不存在或已收回"
        : raw === "daily copy limit exceeded"
          ? "今日复制次数已达上限(30 次)"
          : raw.startsWith("image already in wardrobe")
            ? "衣橱里已有同款图片,无法重复复制"
            : raw;
    toastStore.show(translated, "error");
  } finally {
    copying.value = false;
  }
}
</script>

<template>
  <PhoneFrame>
    <div
      class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700"
    >
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <RouterLink :to="{ name: 'plaza' }" class="text-[15px] text-zinc-500"
        >‹ 返回</RouterLink
      >
      <h1 class="text-xl font-semibold flex-1 text-center truncate">
        {{ detail?.name ?? "搭配详情" }}
      </h1>
      <span class="w-12"></span>
    </div>

    <div class="flex-1 overflow-y-auto pb-28">
      <p v-if="loading" class="mt-6 text-center text-[15px] text-zinc-400">
        加载中…
      </p>

      <div
        v-else-if="notFound"
        class="mt-12 px-5 text-center text-[15px] text-zinc-500"
      >
        <div class="text-4xl">🔍</div>
        <p class="mt-3">搭配不存在或已收回</p>
        <RouterLink
          :to="{ name: 'plaza' }"
          class="mt-6 inline-block px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
        >
          返回广场
        </RouterLink>
      </div>

      <div v-else-if="detail" class="px-5 mt-2 flex flex-col gap-4">
        <div class="flex flex-wrap items-center gap-2">
          <span class="px-2 py-0.5 rounded-full bg-zinc-900 text-white text-[10px]">
            {{ detail.occasion }}
          </span>
          <span
            v-for="s in detail.seasons"
            :key="s"
            class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 text-[10px] ring-1 ring-amber-200"
          >
            {{ SEASON_LABELS[s] ?? s }}
          </span>
        </div>
        <div class="flex items-center justify-between text-xs text-zinc-500">
          <span
            :class="
              detail.copy_count > 0
                ? 'text-emerald-600 font-medium'
                : 'text-zinc-400'
            "
          >
            被复制 {{ detail.copy_count }} 次
          </span>
          <span class="text-zinc-400"
            >公开于 {{ formatRelativeFromNow(detail.published_at) }}</span
          >
        </div>

        <!-- PlazaItem grid: 2 columns, card per item, thumb on top of
             meta line (category · primary color). Matches the
             13.2 spec's "grid 2 列" + "每行 [thumb] [name] [类别]
             [主色]" layout. -->
        <div class="grid grid-cols-2 gap-3">
          <div
            v-for="it in detail.items"
            :key="it.id"
            class="rounded-2xl overflow-hidden bg-zinc-50 ring-1 ring-zinc-200"
          >
            <div class="aspect-square bg-zinc-100 ring-1 ring-zinc-200/40 overflow-hidden">
              <img
                v-if="it.image_url"
                :src="imageSrc(it.image_url)"
                :alt="it.name ?? '衣物'"
                class="w-full h-full object-cover"
              />
            </div>
            <div class="p-2">
              <p class="text-xs font-medium text-zinc-900 truncate">
                {{ it.name ?? CATEGORY_LABELS[it.category] ?? it.category }}
              </p>
              <p class="mt-0.5 text-[10px] text-zinc-500">
                {{ CATEGORY_LABELS[it.category] ?? it.category }} ·
                {{ it.color_primary }}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Sticky copy button. Positioned at the bottom of the PhoneFrame
         with a soft white-to-transparent gradient so the button
         doesn't visually clash with the last row of items. -->
    <div
      v-if="detail"
      class="absolute left-0 right-0 bottom-0 px-5 pb-6 pt-3 bg-gradient-to-t from-white via-white/95 to-transparent"
    >
      <button
        type="button"
        :disabled="copying"
        @click="onCopy"
        data-testid="plaza-copy-btn"
        class="w-full py-3 rounded-2xl bg-emerald-500 text-white text-[15px] font-medium disabled:opacity-60"
      >
        {{ copying ? "复制中…" : "复制这套搭配" }}
      </button>
    </div>
  </PhoneFrame>
</template>
