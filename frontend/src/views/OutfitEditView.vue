<script setup lang="ts">
/**
 * Edit an existing Outfit (issue 05).
 *
 * Same shape as OutfitCreateView but pre-fills from GET /outfits/{id}
 * and PATCHes on save. The picker grid is the user's current wardrobe;
 * if items have been deleted since the outfit was created, the picker
 * will simply not include them, but the stored item_ids still contain
 * them — the server's PATCH validator catches mismatches.
 *
 * Issue 12.2: this view also hosts the "公开到灵感广场" switch
 * (issue 12.1, user story 51). Publishing is a state-transition
 * with a one-line irreversibility hint ("复制后原作者修改不影响
 * 已复制版本"), so we gate it behind PublishConfirmModal instead
 * of toggling straight through. Unpublish is reversible on the
 * spot, so it runs directly with a toast.
 */
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useOutfitStore, type Outfit } from "@/stores/outfit";
import { useWardrobeStore, type Season } from "@/stores/wardrobe";
import { useToastStore } from "@/stores/toast";
import { formatLastWorn, isLongUnworn } from "@/utils/wear";
import PhoneFrame from "@/components/PhoneFrame.vue";
import PublishConfirmModal from "@/components/PublishConfirmModal.vue";

const route = useRoute();
const router = useRouter();
const outfitStore = useOutfitStore();
const wardrobeStore = useWardrobeStore();
const toastStore = useToastStore();

const outfitId = computed(() => String(route.params.id));
const loading = ref(true);
const notFound = ref(false);

// We need `wear_count` + `last_worn_at` for the header (issue 11.3) so
// we keep a ref to the fetched outfit. After a successful PATCH the
// server returns the updated copy — we overwrite this ref so the
// "共穿 X 次" / "上次穿" stays correct without a re-fetch.
const fetchedOutfit = ref<Outfit | null>(null);

// Issue 12.2: visibility toggle state. We mirror the chip's idea —
// optimistically update `fetchedOutfit` only on confirmed publish /
// unpublish so a failure leaves the UI in the right shape.
const showPublishModal = ref(false);
const publishToggling = ref(false);
// copy-count is the owner's feedback signal only (issue 12.1). We
// fetch on mount and re-fetch after every publish / unpublish so the
// chip stays in sync without polling.
const copyCount = ref<number>(0);

const name = ref("");
const selectedItemIds = ref<Set<string>>(new Set());
const occasion = ref<string>("");
const customOccasionInput = ref<string>("");
const seasons = ref<Set<Season>>(new Set());

async function load() {
  loading.value = true;
  notFound.value = false;
  const [outfit] = await Promise.all([
    outfitStore.getOutfit(outfitId.value),
    wardrobeStore.fetchItems({ status: "confirmed" }),
    outfitStore.fetchMyOccasions(),
  ]);
  if (!outfit) {
    notFound.value = true;
    loading.value = false;
    return;
  }
  fetchedOutfit.value = outfit;
  name.value = outfit.name;
  selectedItemIds.value = new Set(outfit.item_ids);
  occasion.value = outfit.occasion;
  seasons.value = new Set(outfit.seasons);
  loading.value = false;
  // Issue 12.2: load the owner's copy-count alongside the outfit.
  // Doesn't gate the form — the chip can render as 0 if the request
  // fails or the endpoint is temporarily unavailable.
  copyCount.value = await outfitStore.fetchCopyCount(outfitId.value);
}

onMounted(load);

watch(occasion, (v) => {
  if (!outfitStore.myOccasions.fixed.includes(v) && !outfitStore.myOccasions.custom.includes(v)) {
    customOccasionInput.value = v;
  } else {
    customOccasionInput.value = "";
  }
});

function applyCustomOccasion() {
  const v = customOccasionInput.value.trim();
  if (!v) return;
  occasion.value = v;
  customOccasionInput.value = "";
}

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
    !loading.value &&
    !notFound.value &&
    name.value.trim().length > 0 &&
    selectedItemIds.value.size > 0 &&
    occasion.value.trim().length > 0 &&
    seasons.value.size > 0,
);

async function onSubmit() {
  if (!canSubmit.value) return;
  const updated = await outfitStore.updateOutfit(outfitId.value, {
    name: name.value.trim(),
    item_ids: Array.from(selectedItemIds.value),
    occasion: occasion.value.trim(),
    seasons: Array.from(seasons.value),
  });
  if (updated) {
    // Refresh the local copy so the header's "共穿 X 次" / "上次穿"
    // stays correct after PATCH (issue 11.3).
    fetchedOutfit.value = updated;
    router.push({ name: "outfits" });
  }
}

async function onDelete() {
  // Use the locally-fetched copy, not the list store (which may be
  // stale if the user navigated directly via /outfits/:id/edit).
  const o = fetchedOutfit.value;
  const wearLine = o && o.wear_count > 0 ? `历史 ${o.wear_count} 次穿着将保留为 id 引用。\n` : "";
  if (
    !confirm(`删除搭配「${o?.name ?? ""}」?\n${wearLine}此后衣橱与推荐中不再出现。`)
  ) {
    return;
  }
  const ok = await outfitStore.deleteOutfit(outfitId.value);
  if (ok) router.push({ name: "outfits" });
}

// ---------- visibility toggle (issue 12.2) ----------

/**
 * Click handler for the visibility switch. Only fires when the user
 * taps the switch directly — the visual state of the switch is
 * derived from `fetchedOutfit.is_public`, so this just decides which
 * direction to go:
 *   - OFF → ON: pop the confirmation modal. The actual fetch happens
 *     in `onPublishConfirm`.
 *   - ON → OFF: run straight through. Unpublish is fully reversible
 *     so a confirmation would just be friction.
 */
async function onPublishToggle() {
  if (!fetchedOutfit.value || publishToggling.value) return;
  if (!fetchedOutfit.value.is_public) {
    showPublishModal.value = true;
    return;
  }
  publishToggling.value = true;
  const updated = await outfitStore.togglePublish(outfitId.value, false);
  publishToggling.value = false;
  if (updated) {
    fetchedOutfit.value = updated;
    toastStore.show("已收回", "success");
    // Refetch copy-count — the row count is unchanged but the request
    // also exercises the ownership check (catches a session that has
    // silently lost its outfit access, e.g. token rotation).
    copyCount.value = await outfitStore.fetchCopyCount(outfitId.value);
  } else {
    toastStore.show(outfitStore.error ?? "收回失败", "error");
  }
}

async function onPublishConfirm() {
  publishToggling.value = true;
  const updated = await outfitStore.togglePublish(outfitId.value, true);
  publishToggling.value = false;
  if (updated) {
    fetchedOutfit.value = updated;
    showPublishModal.value = false;
    toastStore.show("已公开", "success");
    copyCount.value = await outfitStore.fetchCopyCount(outfitId.value);
  } else {
    // Modal stays open so the user can retry without re-typing.
    toastStore.show(outfitStore.error ?? "公开失败", "error");
  }
}

function onPublishCancel() {
  if (publishToggling.value) return;
  showPublishModal.value = false;
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">编辑搭配</h1>
      <span class="w-10"></span>
    </div>

    <!-- Issue 11.3: wear-stat header. Rendered once we have the
         fetched copy. The amber chip appears when last_worn_at is
         more than 30 days ago (or never worn) — see utils/wear.ts. -->
    <div v-if="fetchedOutfit" class="px-5 pb-2">
      <div
        :class="[
          'flex items-center gap-2 px-3 py-2 rounded-xl text-xs',
          isLongUnworn(fetchedOutfit.last_worn_at)
            ? 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
            : 'bg-zinc-50 text-zinc-600 ring-1 ring-zinc-200',
        ]"
      >
        <span>共穿 {{ fetchedOutfit.wear_count }} 次</span>
        <span aria-hidden="true">·</span>
        <span>上次穿:{{ formatLastWorn(fetchedOutfit.last_worn_at) }}</span>
        <span
          v-if="isLongUnworn(fetchedOutfit.last_worn_at) && fetchedOutfit.wear_count > 0"
          class="ml-auto text-[10px] text-amber-700"
        >
          久未穿
        </span>
      </div>
    </div>

    <!-- Issue 12.2: visibility toggle + copy-count chip. Two
         independent rows under the wear-stat header. The toggle is a
         proper ARIA switch; the copy-count chip uses emerald when the
         count is non-zero (positive feedback signal) and zinc
         otherwise. -->
    <div v-if="fetchedOutfit" class="px-5 pb-3 space-y-2">
      <!-- Visibility switch -->
      <div
        class="flex items-center gap-3 px-3 py-2 rounded-xl bg-zinc-50
               ring-1 ring-zinc-200 text-xs"
      >
        <div class="flex-1">
          <p class="text-zinc-700">公开到灵感广场</p>
          <p class="text-[10px] text-zinc-400 mt-0.5">
            {{ fetchedOutfit.is_public ? "其他用户可在灵感广场看到并复制" : "仅自己可见" }}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          :aria-checked="fetchedOutfit.is_public"
          :disabled="publishToggling"
          @click="onPublishToggle"
          data-testid="publish-toggle"
          :class="[
            'relative inline-flex h-6 w-11 items-center rounded-full transition-colors',
            'disabled:opacity-50 disabled:cursor-not-allowed',
            fetchedOutfit.is_public ? 'bg-emerald-500' : 'bg-zinc-300',
          ]"
        >
          <span
            :class="[
              'inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform',
              fetchedOutfit.is_public ? 'translate-x-5' : 'translate-x-0.5',
            ]"
          />
        </button>
      </div>

      <!-- Copy-count chip — owner's feedback signal only. -->
      <div
        :class="[
          'flex items-center gap-2 px-3 py-2 rounded-xl text-xs',
          copyCount > 0
            ? 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200'
            : 'bg-zinc-50 text-zinc-500 ring-1 ring-zinc-200',
        ]"
        data-testid="copy-count-chip"
      >
        <span>被复制 {{ copyCount }} 次</span>
      </div>
    </div>

    <div v-if="loading" class="flex-1 flex items-center justify-center text-[15px] text-zinc-400">
      加载中…
    </div>

    <div v-else-if="notFound" class="flex-1 flex flex-col items-center justify-center text-[15px] text-zinc-500">
      <p>搭配不存在或已删除</p>
      <button
        class="mt-4 px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
        @click="router.push({ name: 'outfits' })"
      >
        返回搭配列表
      </button>
    </div>

    <template v-else>
      <div class="flex-1 overflow-y-auto px-5">
        <!-- Name -->
        <label class="block mt-2">
          <span class="text-xs text-zinc-500">名称(必填)</span>
          <input
            v-model="name"
            type="text"
            maxlength="120"
            class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-[15px]"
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
          <span class="text-xs text-zinc-500">
            选择衣物(已选 {{ selectedItemIds.size }} 件)
          </span>
          <p
            v-if="wardrobeStore.items.length === 0 && !wardrobeStore.loading"
            class="mt-3 text-xs text-zinc-400"
          >
            衣橱是空的,无法编辑搭配里的衣物。
          </p>
          <ul v-else class="mt-2 grid grid-cols-3 gap-2">
            <li v-for="it in wardrobeStore.items" :key="it.id">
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

        <button
          @click="onDelete"
          class="mt-6 w-full py-2.5 rounded-xl border border-rose-200 text-rose-600 text-[15px]"
        >
          删除这套搭配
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
          :disabled="!canSubmit || outfitStore.loading"
          @click="onSubmit"
          class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
                 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {{ outfitStore.loading ? "保存中…" : "保存" }}
        </button>
      </div>
    </template>

    <!-- Issue 12.2: visibility confirm modal. The component itself
         uses <Teleport to="body">, so its DOM ends up at body level
         regardless of where it's mounted here — that's what lets it
         escape <PhoneFrame>'s overflow-hidden. We're free to keep it
         inside the frame in the template; the visual position is
         anchored to the viewport. -->
    <PublishConfirmModal
      :open="showPublishModal"
      :submitting="publishToggling"
      @cancel="onPublishCancel"
      @confirm="onPublishConfirm"
    />
  </PhoneFrame>
</template>