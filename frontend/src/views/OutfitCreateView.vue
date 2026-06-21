<script setup lang="ts">
/**
 * Create Outfit (issue 05).
 *
 * Multi-select item picker (the user's confirmed wardrobe), name,
 * occasion (5 fixed + custom + learned "我的场合"), seasons. Submit
 * POSTs to /outfits and routes back to the list.
 */
import { computed, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useOutfitStore } from "@/stores/outfit";
import { useWardrobeStore, type Season } from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const router = useRouter();
const outfitStore = useOutfitStore();
const wardrobeStore = useWardrobeStore();

const name = ref("");
const selectedItemIds = ref<Set<string>>(new Set());
const occasion = ref<string>("");
const customOccasionInput = ref<string>("");
const seasons = ref<Set<Season>>(new Set());

onMounted(async () => {
  await Promise.all([
    wardrobeStore.fetchItems({ status: "confirmed" }),
    outfitStore.fetchMyOccasions(),
  ]);
});

// When the user types a custom occasion and presses the "+" button,
// fold it into `occasion` (so submit picks it up) and refetch 我的场合
// after save so the chip appears in the quick list.
function applyCustomOccasion() {
  const v = customOccasionInput.value.trim();
  if (!v) return;
  occasion.value = v;
  customOccasionInput.value = "";
}

// Watching `occasion` keeps the custom-input from going stale when the
// user clicks a chip — the chip value mirrors into the field for clarity.
watch(occasion, (v) => {
  if (!outfitStore.myOccasions.fixed.includes(v) && !outfitStore.myOccasions.custom.includes(v)) {
    customOccasionInput.value = v;
  } else {
    customOccasionInput.value = "";
  }
});

function toggleSeason(s: Season) {
  if (seasons.value.has(s)) seasons.value.delete(s);
  else seasons.value.add(s);
  seasons.value = new Set(seasons.value);
}

function toggleItem(id: string) {
  if (selectedItemIds.value.has(id)) selectedItemIds.value.delete(id);
  else selectedItemIds.value.add(id);
  selectedItemIds.value = new Set(selectedItemIds.value);
}

const CATEGORY_LABELS: Record<string, string> = {
  top: "上装",
  bottom: "下装",
  outer: "外套",
  shoe: "鞋",
  bag: "包",
  accessory: "配饰",
};

const SEASONS: { value: Season; label: string }[] = [
  { value: "spring", label: "春" },
  { value: "summer", label: "夏" },
  { value: "autumn", label: "秋" },
  { value: "winter", label: "冬" },
];

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";
function imageSrc(url: string): string {
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

const canSubmit = computed(
  () =>
    name.value.trim().length > 0 &&
    selectedItemIds.value.size > 0 &&
    occasion.value.trim().length > 0 &&
    seasons.value.size > 0,
);

async function onSubmit() {
  if (!canSubmit.value) return;
  const created = await outfitStore.createOutfit({
    name: name.value.trim(),
    item_ids: Array.from(selectedItemIds.value),
    occasion: occasion.value.trim(),
    seasons: Array.from(seasons.value),
  });
  if (created) router.push({ name: "outfits" });
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">创建搭配</h1>
      <span class="w-10"></span>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <!-- Name -->
      <label class="block mt-2">
        <span class="text-xs text-zinc-500">名称(必填)</span>
        <input
          v-model="name"
          type="text"
          maxlength="120"
          class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px]"
          placeholder="例: 周末出游"
        />
      </label>

      <!-- Occasion -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">场合(必选)</span>
        <div class="mt-2 flex flex-wrap gap-1.5">
          <button
            v-for="o in outfitStore.myOccasions.fixed"
            :key="o"
            @click="occasion = o"
            :class="[
              'px-3 py-1.5 rounded-full text-xs border',
              occasion === o
                ? 'bg-zinc-900 text-white border-zinc-900'
                : 'bg-white text-zinc-700 border-zinc-200',
            ]"
          >
            {{ o }}
          </button>
        </div>
        <div v-if="outfitStore.myOccasions.custom.length > 0" class="mt-3">
          <span class="text-[10px] text-zinc-400">我的场合</span>
          <div class="mt-1 flex flex-wrap gap-1.5">
            <button
              v-for="o in outfitStore.myOccasions.custom"
              :key="o"
              @click="occasion = o"
              :class="[
                'px-3 py-1.5 rounded-full text-xs border',
                occasion === o
                  ? 'bg-amber-50 text-amber-800 border-amber-300'
                  : 'bg-white text-zinc-700 border-zinc-200',
              ]"
            >
              {{ o }}
            </button>
          </div>
        </div>
        <div class="mt-2 flex gap-2">
          <input
            v-model="customOccasionInput"
            type="text"
            maxlength="32"
            class="flex-1 px-3 py-2 rounded-xl border border-zinc-300 outline-none text-xs"
            placeholder="自定义场合"
            @keydown.enter.prevent="applyCustomOccasion"
          />
          <button
            type="button"
            @click="applyCustomOccasion"
            class="px-3 py-2 rounded-xl border border-zinc-300 text-xs text-zinc-700"
          >
            +
          </button>
        </div>
      </div>

      <!-- Seasons -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">季节(至少 1 个)</span>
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

      <!-- Item picker -->
      <div class="mt-4">
        <div class="flex items-baseline justify-between">
          <span class="text-xs text-zinc-500">
            选择衣物(已选 {{ selectedItemIds.size }} 件)
          </span>
        </div>
        <p
          v-if="wardrobeStore.items.length === 0 && !wardrobeStore.loading"
          class="mt-3 text-xs text-zinc-400"
        >
          衣橱还是空的,先去
          <RouterLink :to="{ name: 'add-clothing' }" class="text-zinc-900 underline">
            录入衣物
          </RouterLink>
          再创建搭配。
        </p>
        <ul v-else class="mt-2 grid grid-cols-3 gap-2">
          <li
            v-for="it in wardrobeStore.items"
            :key="it.id"
          >
            <button
              type="button"
              @click="toggleItem(it.id)"
              :class="[
                'relative block w-full aspect-square rounded-lg overflow-hidden ring-2',
                selectedItemIds.has(it.id)
                  ? 'ring-amber-500'
                  : 'ring-transparent',
              ]"
            >
              <img
                :src="imageSrc(it.image_url)"
                :alt="it.name ?? '衣物'"
                class="w-full h-full object-cover"
              />
              <span
                v-if="selectedItemIds.has(it.id)"
                class="absolute top-1 right-1 w-5 h-5 rounded-full bg-amber-500 text-white text-xs flex items-center justify-center"
              >
                ✓
              </span>
              <span
                class="absolute bottom-0 left-0 right-0 px-1 py-0.5 bg-black/50 text-white text-[10px] truncate"
              >
                {{ CATEGORY_LABELS[it.category] ?? it.category }}
              </span>
            </button>
          </li>
        </ul>
      </div>

      <p v-if="outfitStore.error" class="mt-3 text-[15px] text-rose-600">{{ outfitStore.error }}</p>
    </div>

    <div class="px-5 pb-6 pt-3 flex gap-3 border-t border-zinc-100">
      <button
        class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-[15px]"
        @click="router.back()"
      >
        取消
      </button>
      <button
        :disabled="!canSubmit || outfitStore.loading"
        @click="onSubmit"
        class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
               disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {{ outfitStore.loading ? "保存中…" : "保存搭配" }}
      </button>
    </div>
  </PhoneFrame>
</template>