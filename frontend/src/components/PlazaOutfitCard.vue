<script setup lang="ts">
/**
 * PlazaOutfitCard (issue 13.2).
 *
 * 2x2 thumbnail grid + "+N" badge + occasion/season chips + footer
 * with copy count + relative publish time.
 *
 * Privacy stance: no author identity anywhere on the card. The plaza
 * schema doesn't expose it, and we never look it up.
 */
import { computed } from "vue";
import { RouterLink } from "vue-router";
import type { PlazaOutfitSummary } from "@/stores/plaza";
import { formatRelativeFromNow } from "@/utils/wear";

const props = defineProps<{ outfit: PlazaOutfitSummary }>();

const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ??
  "http://localhost:8000";
function imageSrc(url: string): string {
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

const SEASON_LABELS: Record<string, string> = {
  spring: "春",
  summer: "夏",
  autumn: "秋",
  winter: "冬",
};

// Pad to 4 slots so the grid always renders 2x2, even when the source
// outfit has fewer than 4 live items. Empty slots render the "?"
// placeholder. `has_more_items` is server-side truth so the "+N"
// badge hides on shorter outfits.
const slots = computed(() => {
  const out: { id: string; url: string | null; name: string | null }[] = [];
  for (let i = 0; i < 4; i++) {
    const t = props.outfit.thumbnails[i];
    if (t) {
      out.push({ id: t.id, url: imageSrc(t.image_url), name: t.name });
    } else {
      out.push({ id: `empty-${i}`, url: null, name: null });
    }
  }
  return out;
});

const relative = computed(() =>
  formatRelativeFromNow(props.outfit.published_at),
);
</script>

<template>
  <RouterLink
    :to="{ name: 'plaza-detail', params: { id: outfit.id } }"
    class="block rounded-2xl overflow-hidden bg-zinc-50 ring-1 ring-zinc-200"
    data-testid="plaza-card"
  >
    <!-- 2x2 thumbnail grid (filled or empty slot) -->
    <div class="relative grid grid-cols-2 gap-px bg-zinc-200 aspect-square">
      <div
        v-for="slot in slots"
        :key="slot.id"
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
        v-if="outfit.has_more_items"
        class="absolute right-2 top-2 px-2 py-0.5 rounded-full bg-black/60 text-white text-[10px]"
      >
        +{{ outfit.item_count - 4 }}
      </div>
    </div>
    <div class="p-3">
      <p class="text-base font-medium text-zinc-900 truncate">
        {{ outfit.name }}
      </p>
      <div class="mt-1.5 flex flex-wrap gap-1">
        <span class="px-2 py-0.5 rounded-full bg-zinc-900 text-white text-[10px]">
          {{ outfit.occasion }}
        </span>
        <span
          v-for="s in outfit.seasons"
          :key="s"
          class="px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 text-[10px] ring-1 ring-amber-200"
        >
          {{ SEASON_LABELS[s] ?? s }}
        </span>
      </div>
      <div class="mt-2 flex items-center justify-between text-[11px]">
        <!-- emerald when anyone has copied this; neutral grey when 0.
             The popular-vs-cold contrast is a tiny nudge to surface
             the social proof the plaza exists for. -->
        <span
          :class="
            outfit.copy_count > 0
              ? 'text-emerald-600 font-medium'
              : 'text-zinc-400'
          "
        >
          被复制 {{ outfit.copy_count }} 次
        </span>
        <span class="text-zinc-400">{{ relative }}</span>
      </div>
    </div>
  </RouterLink>
</template>
