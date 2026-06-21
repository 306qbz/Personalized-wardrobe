<script setup lang="ts">
/**
 * WearTodayView (issue 06): mark "今天穿了 X".
 *
 * Flow:
 *  1. User picks an Outfit from their list, OR
 *  2. User taps "从衣橱选 1 件 → 创建单件 Outfit" — picks 1 ClothingItem,
 *     names the outfit, and the view auto-creates it.
 *  3. User picks a date (default today, can back-date).
 *  4. Submit → POST /wear-records → toast → route to history.
 *
 * The single-item outfit flow (step 2) is what the user story 28 calls
 * for: ADR-0001 means a wear record must reference an Outfit, so a user
 * wanting to log "今天穿了 X 单品" has to first create a 1-item outfit.
 * We make that one tap deep.
 */
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useOutfitStore, type Outfit } from "@/stores/outfit";
import { useWardrobeStore, type ClothingItem, type Season } from "@/stores/wardrobe";
import { useWearStore } from "@/stores/wear";
import PhoneFrame from "@/components/PhoneFrame.vue";

const router = useRouter();
const outfitStore = useOutfitStore();
const wardrobeStore = useWardrobeStore();
const wearStore = useWearStore();

const selectedOutfitId = ref<string>("");
const dateInput = ref<string>(todayISO());

const showSingleItemForm = ref<boolean>(false);
const singleItemPick = ref<string>("");
const singleItemName = ref<string>("");

onMounted(async () => {
  await Promise.all([
    outfitStore.fetchOutfits(),
    wardrobeStore.fetchItems({ status: "confirmed" }),
  ]);
});

function todayISO(): string {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

const canSubmit = computed(
  () => !!selectedOutfitId.value && !!dateInput.value && !wearStore.loading,
);

const CATEGORY_LABELS: Record<string, string> = {
  top: "上装",
  bottom: "下装",
  outer: "外套",
  shoe: "鞋",
  bag: "包",
  accessory: "配饰",
};

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";
function imageSrc(url: string): string {
  if (url.startsWith("http")) return url;
  return API_BASE + url;
}

function thumbFor(o: Outfit) {
  const ids = o.item_ids.slice(0, 4);
  return ids.map((id) => {
    const it = wardrobeStore.items.find((i) => i.id === id);
    return it ? imageSrc(it.image_url) : null;
  });
}

function moreCount(o: Outfit): number {
  return Math.max(0, o.item_ids.length - 4);
}

function pickOutfit(id: string) {
  selectedOutfitId.value = id;
  // Auto-collapse the single-item form once an outfit is picked — the
  // user clearly changed their mind.
  showSingleItemForm.value = false;
}

function startSingleItemForm() {
  showSingleItemForm.value = true;
  singleItemPick.value = "";
  singleItemName.value = "";
}

const canCreateSingleItem = computed(
  () => !!singleItemPick.value && singleItemName.value.trim().length > 0 && !outfitStore.loading,
);

async function createSingleItemOutfit() {
  if (!canCreateSingleItem.value) return;
  const item: ClothingItem | undefined = wardrobeStore.items.find(
    (i) => i.id === singleItemPick.value,
  );
  if (!item) return;
  // Auto-derive: seasons come from the item, occasion is a fixed marker
  // "单穿" so the "我的场合" chip list (if shown) recognises it as a
  // user-created custom value. Name is whatever the user typed.
  const seasons: Season[] = (item.seasons as Season[]).length
    ? (item.seasons as Season[])
    : ["spring" as Season];
  const created = await outfitStore.createOutfit({
    name: singleItemName.value.trim(),
    item_ids: [item.id],
    occasion: "单穿",
    seasons,
  });
  if (created) {
    selectedOutfitId.value = created.id;
    showSingleItemForm.value = false;
  }
}

async function onSubmit() {
  if (!canSubmit.value) return;
  const record = await wearStore.markWear({
    outfit_id: selectedOutfitId.value,
    date: dateInput.value,
  });
  if (record) {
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
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">今天穿了</h1>
      <RouterLink :to="{ name: 'wear-history' }" class="text-xs text-zinc-500">历史</RouterLink>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <!-- Date picker — default today. -->
      <label class="block mt-2">
        <span class="text-xs text-zinc-500">日期</span>
        <input
          v-model="dateInput"
          type="date"
          :max="todayISO()"
          class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px]"
        />
      </label>

      <!-- Existing outfits -->
      <div class="mt-4">
        <span class="text-xs text-zinc-500">从搭配选</span>
        <p
          v-if="outfitStore.items.length === 0 && !outfitStore.loading"
          class="mt-2 text-xs text-zinc-400"
        >
          还没有搭配,使用下方“从衣橱选 1 件”创建单件搭配。
        </p>
        <ul v-else class="mt-2 flex flex-col gap-2">
          <li v-for="o in outfitStore.items" :key="o.id">
            <button
              type="button"
              @click="pickOutfit(o.id)"
              :class="[
                'w-full text-left p-3 rounded-2xl ring-1',
                selectedOutfitId === o.id
                  ? 'ring-amber-500 bg-amber-50'
                  : 'ring-zinc-200 bg-white',
              ]"
            >
              <div class="flex gap-2">
                <div class="grid grid-cols-2 gap-px bg-zinc-200 w-16 h-16 rounded-lg overflow-hidden flex-shrink-0">
                  <div
                    v-for="(src, i) in thumbFor(o)"
                    :key="i"
                    class="bg-zinc-100"
                  >
                    <img
                      v-if="src"
                      :src="src"
                      :alt="o.name"
                      class="w-full h-full object-cover"
                    />
                  </div>
                </div>
                <div class="flex-1 min-w-0">
                  <p class="text-[15px] font-medium text-zinc-900 truncate">{{ o.name }}</p>
                  <p class="mt-1 text-[10px] text-zinc-500">
                    {{ o.occasion }} · {{ o.item_ids.length }} 件
                    <span v-if="o.wear_count > 0"> · 已穿 {{ o.wear_count }} 次</span>
                  </p>
                  <p v-if="moreCount(o) > 0" class="text-[10px] text-zinc-400">
                    +{{ moreCount(o) }} 张缩略图
                  </p>
                </div>
                <span
                  v-if="selectedOutfitId === o.id"
                  class="w-5 h-5 self-start rounded-full bg-amber-500 text-white text-xs flex items-center justify-center"
                >
                  ✓
                </span>
              </div>
            </button>
          </li>
        </ul>
      </div>

      <!-- Single-item outfit inline flow (user story 28) -->
      <div class="mt-5 border-t border-zinc-100 pt-4">
        <button
          v-if="!showSingleItemForm"
          @click="startSingleItemForm"
          class="w-full text-left p-3 rounded-2xl ring-1 ring-zinc-200 bg-white text-[15px] text-zinc-700"
        >
          + 从衣橱选 1 件 → 创建单件搭配
        </button>
        <div v-else class="p-3 rounded-2xl ring-1 ring-amber-200 bg-amber-50/50">
          <p class="text-xs text-zinc-600">从衣橱选 1 件 → 创建单件搭配</p>

          <label class="block mt-2">
            <span class="text-[10px] text-zinc-500">搭配名称</span>
            <input
              v-model="singleItemName"
              type="text"
              maxlength="120"
              placeholder="例: 周末白T"
              class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px] bg-white"
            />
          </label>

          <p class="mt-2 text-[10px] text-zinc-500">选择衣物(只选 1 件)</p>
          <p
            v-if="wardrobeStore.items.length === 0 && !wardrobeStore.loading"
            class="mt-1 text-xs text-zinc-400"
          >
            衣橱还是空的,先去
            <RouterLink :to="{ name: 'add-clothing' }" class="text-zinc-900 underline">
              录入衣物
            </RouterLink>
            再标记。
          </p>
          <ul v-else class="mt-2 grid grid-cols-3 gap-2">
            <li v-for="it in wardrobeStore.items" :key="it.id">
              <button
                type="button"
                @click="singleItemPick = it.id"
                :class="[
                  'relative block w-full aspect-square rounded-lg overflow-hidden ring-2',
                  singleItemPick === it.id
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
                  v-if="singleItemPick === it.id"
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

          <div class="mt-3 flex gap-2">
            <button
              @click="showSingleItemForm = false"
              class="flex-1 py-2 rounded-xl border border-zinc-300 text-xs text-zinc-700 bg-white"
            >
              取消
            </button>
            <button
              :disabled="!canCreateSingleItem"
              @click="createSingleItemOutfit"
              class="flex-1 py-2 rounded-xl bg-zinc-900 text-white text-xs font-medium
                     disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {{ outfitStore.loading ? "创建中…" : "创建并选中" }}
            </button>
          </div>
        </div>
      </div>

      <p v-if="wearStore.error" class="mt-3 text-[15px] text-rose-600">{{ wearStore.error }}</p>
    </div>

    <div class="px-5 pb-6 pt-3 flex gap-3 border-t border-zinc-100">
      <button
        class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-[15px]"
        @click="router.back()"
      >
        取消
      </button>
      <button
        :disabled="!canSubmit"
        @click="onSubmit"
        class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
               disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {{ wearStore.loading ? "标记中…" : "标记今天穿了" }}
      </button>
    </div>
  </PhoneFrame>
</template>
