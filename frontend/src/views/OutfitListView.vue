<script setup lang="ts">
/**
 * Outfit list (issue 05).
 *
 * Cards: name, occasion chip, season chips, 2x2 thumbnail grid composed
 * from the first 4 ClothingItems. Tap a card to edit; delete button is
 * a sibling of the card to avoid clobbering the navigation.
 *
 * Thumbnails come from the wardrobe store — we fetch all confirmed items
 * once on mount and join client-side. For MVP scale (< 200 items) this
 * is fine; if it ever becomes a bottleneck, /outfits could embed the
 * items inline.
 */
import { computed, onMounted } from "vue";
import { RouterLink, useRouter } from "vue-router";
import { useOutfitStore, type Outfit } from "@/stores/outfit";
import { useWardrobeStore } from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const outfitStore = useOutfitStore();
const wardrobeStore = useWardrobeStore();
const router = useRouter();

onMounted(async () => {
  await Promise.all([
    outfitStore.fetchOutfits(),
    wardrobeStore.fetchItems({ status: "confirmed" }),
  ]);
});

const itemsById = computed(() => {
  const m = new Map<string, (typeof wardrobeStore.items)[number]>();
  for (const it of wardrobeStore.items) m.set(it.id, it);
  return m;
});

const SEASON_LABELS: Record<string, string> = {
  spring: "春",
  summer: "夏",
  autumn: "秋",
  winter: "冬",
};

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";
function imageSrc(url: string): string {
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

function firstFour(outfit: Outfit) {
  const out: { id: string; url: string | null; name: string | null }[] = [];
  for (const id of outfit.item_ids.slice(0, 4)) {
    const it = itemsById.value.get(id);
    out.push({
      id,
      url: it ? imageSrc(it.image_url) : null,
      name: it?.name ?? null,
    });
  }
  return out;
}

function moreCount(outfit: Outfit): number {
  return Math.max(0, outfit.item_ids.length - 4);
}

async function onDelete(o: Outfit, ev: Event) {
  ev.stopPropagation();
  // Issue 06 will populate `wear_count`; for now it's always 0. The
  // prompt is generic so the user sees the correct framing once that
  // lands.
  const wearLine =
    o.wear_count > 0
      ? `历史 ${o.wear_count} 次穿着将保留为 id 引用。\n`
      : "";
  if (
    !confirm(
      `删除搭配「${o.name}」?\n${wearLine}此后衣橱与推荐中不再出现。`,
    )
  ) {
    return;
  }
  await outfitStore.deleteOutfit(o.id);
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center justify-between">
      <h1 class="text-xl font-semibold">我的搭配</h1>
      <RouterLink :to="{ name: 'home' }" class="text-xs text-zinc-500">返回</RouterLink>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <p v-if="outfitStore.loading" class="mt-6 text-center text-[15px] text-zinc-400">加载中…</p>

      <div
        v-else-if="outfitStore.items.length === 0"
        class="mt-10 text-center text-[15px] text-zinc-400"
      >
        还没有搭配
        <div class="mt-4">
          <RouterLink
            :to="{ name: 'outfit-new' }"
            class="inline-block px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
          >
            创建第一套搭配
          </RouterLink>
        </div>
      </div>

      <ul v-else class="mt-3 flex flex-col gap-3">
        <li
          v-for="o in outfitStore.items"
          :key="o.id"
          class="rounded-2xl overflow-hidden bg-zinc-50 ring-1 ring-zinc-200"
        >
          <RouterLink
            :to="{ name: 'outfit-edit', params: { id: o.id } }"
            class="block"
          >
            <!-- 2x2 thumbnail grid (filled or empty slot) -->
            <div class="relative grid grid-cols-2 gap-px bg-zinc-200 aspect-square">
              <div
                v-for="(slot, i) in firstFour(o)"
                :key="i"
                class="bg-zinc-100 ring-1 ring-inset ring-zinc-200/40 overflow-hidden"
              >
                <img
                  v-if="slot.url"
                  :src="slot.url"
                  :alt="slot.name ?? '衣物'"
                  class="w-full h-full object-cover"
                />
                <div
                  v-else
                  class="w-full h-full flex items-center justify-center text-[10px] text-zinc-400"
                >
                  ?
                </div>
              </div>
              <div
                v-if="moreCount(o) > 0"
                class="absolute right-2 top-2 px-2 py-0.5 rounded-full bg-black/60 text-white text-[10px]"
              >
                +{{ moreCount(o) }}
              </div>
            </div>
            <div class="p-3">
              <p class="text-[15px] font-medium text-zinc-900 truncate">{{ o.name }}</p>
              <div class="mt-1.5 flex flex-wrap gap-1">
                <span
                  class="px-2 py-0.5 rounded-full bg-zinc-900 text-white text-[10px]"
                >
                  {{ o.occasion }}
                </span>
                <span
                  v-for="s in o.seasons"
                  :key="s"
                  class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 text-[10px] ring-1 ring-amber-200"
                >
                  {{ SEASON_LABELS[s] ?? s }}
                </span>
              </div>
            </div>
          </RouterLink>
          <div class="px-3 pb-3">
            <button
              @click="onDelete(o, $event)"
              class="text-[10px] text-rose-500"
            >
              删除
            </button>
          </div>
        </li>
      </ul>

      <p v-if="outfitStore.error" class="mt-3 text-[15px] text-rose-600">{{ outfitStore.error }}</p>
    </div>

    <!-- FAB: create -->
    <RouterLink
      :to="{ name: 'outfit-new' }"
      class="absolute right-6 bottom-20 w-14 h-14 rounded-full bg-zinc-900 text-white text-2xl flex items-center justify-center shadow-lg"
    >
      +
    </RouterLink>
  </PhoneFrame>
</template>