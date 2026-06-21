<script setup lang="ts">
/**
 * SaveAsOutfitModal (issue 11.4, user story 43).
 *
 * Bottom-sheet modal for turning a wear record into a fresh outfit.
 * The item list comes from the source outfit (POSTed as `item_ids` is
 * implicit — the server copies them). The user only picks name /
 * occasion / seasons, so the form is a slimmed-down OutfitCreateView.
 *
 * Defaults:
 *   - name = "保存于 {YYYY-MM-DD}"  (per the 11.4 spec)
 *   - occasion = source outfit's occasion (falls back to "" when the
 *     wear record's outfit is soft-deleted; we don't show the modal
 *     for soft-deleted outfits anyway, but defensive)
 *   - seasons = source outfit's seasons (may be empty if the source
 *     outfit stored no seasons — user must pick at least one)
 *
 * Submission is the parent's job — we just emit the payload. The
 * parent owns the success / error toast + navigation.
 */
import { computed, ref, watch } from "vue";
import { useOutfitStore } from "@/stores/outfit";
import type { Season, WearRecord } from "@/stores/wear";

const props = defineProps<{
  wearRecord: WearRecord;
  itemCount: number;
  submitting: boolean;
  errorMessage?: string | null;
}>();

const emit = defineEmits<{
  (e: "submit", payload: { name: string; occasion: string; seasons: Season[] }): void;
  (e: "cancel"): void;
}>();

const outfitStore = useOutfitStore();

// ---------- defaults ----------

function defaultName(date: string): string {
  return `保存于 ${date}`;
}

// Default occasion: source outfit's occasion. The backend embeds the
// resolved value in the wear record response (issue 11.4), so we
// always have it (even when the source is soft-deleted, it's just "").
const sourceOccasion = computed(() => props.wearRecord.outfit_occasion || "");

// The source outfit's item list is opaque to us (we only know it's
// not the placeholder list when outfit_name != "该搭配已删除"). The
// parent's `itemCount` is the safe count for the subtitle; we
// display the parent's value to keep this component dumb.
const subtitle = computed(() => `将创建 1 个新搭配,包含 ${props.itemCount} 件衣物`);

// ---------- local form state ----------

const name = ref<string>("");
const occasion = ref<string>("");
const customOccasionInput = ref<string>("");
const seasons = ref<Set<Season>>(new Set());

// Re-initialise every time the modal opens for a different record.
// The parent's `v-if` toggles the component, but defensively we also
// reset on `wearRecord.id` change in case the parent keeps it mounted.
watch(
  () => props.wearRecord.id,
  () => {
    name.value = defaultName(props.wearRecord.date);
    occasion.value = sourceOccasion.value;
    customOccasionInput.value = "";
    // Default seasons come from the source outfit (embedded in the
    // wear record response, issue 11.4). Empty when the source is
    // soft-deleted — the user must pick at least one to submit.
    seasons.value = new Set(props.wearRecord.outfit_seasons ?? []);
  },
  { immediate: true },
);

// Sync the custom-occasion input box with the current occasion value
// when the user picks from chips / types one in.
watch(occasion, (v) => {
  if (
    !outfitStore.myOccasions.fixed.includes(v) &&
    !outfitStore.myOccasions.custom.includes(v)
  ) {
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

const SEASONS: { value: Season; label: string }[] = [
  { value: "spring", label: "春" },
  { value: "summer", label: "夏" },
  { value: "autumn", label: "秋" },
  { value: "winter", label: "冬" },
];

const canSubmit = computed(
  () =>
    !props.submitting &&
    name.value.trim().length > 0 &&
    occasion.value.trim().length > 0 &&
    seasons.value.size > 0,
);

function onSubmit() {
  if (!canSubmit.value) return;
  emit("submit", {
    name: name.value.trim(),
    occasion: occasion.value.trim(),
    seasons: Array.from(seasons.value),
  });
}

function onBackdropClick(e: MouseEvent) {
  // Only close when the backdrop itself is clicked, not a child.
  if (e.target === e.currentTarget) emit("cancel");
}
</script>

<template>
  <Teleport to="body">
    <div
      class="fixed inset-0 z-40 bg-black/40 flex items-end justify-center"
      @click="onBackdropClick"
    >
      <div
        class="w-[390px] max-w-full bg-white rounded-t-3xl shadow-xl
               max-h-[90vh] flex flex-col overflow-hidden"
        role="dialog"
        aria-modal="true"
      >
        <!-- Drag handle for affordance; non-functional. -->
        <div class="pt-2 pb-1 flex justify-center">
          <span class="w-10 h-1 rounded-full bg-zinc-200"></span>
        </div>

        <div class="px-5 pb-2 flex items-center">
          <h2 class="text-base font-semibold flex-1">保存为搭配</h2>
          <button
            type="button"
            @click="emit('cancel')"
            class="text-sm text-zinc-500"
            aria-label="关闭"
          >
            取消
          </button>
        </div>

        <div class="flex-1 overflow-y-auto px-5 pb-3">
          <p class="text-xs text-zinc-500">{{ subtitle }}</p>

          <!-- Name -->
          <label class="block mt-3">
            <span class="text-xs text-zinc-500">名称(必填)</span>
            <input
              v-model="name"
              type="text"
              maxlength="120"
              class="mt-1 w-full px-3 py-2 rounded-xl border border-zinc-300 outline-none text-sm"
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
                type="button"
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
                  type="button"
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
                type="button"
                @click="toggleSeason(s.value)"
                :class="[
                  'px-3 py-1.5 rounded-full text-sm border',
                  seasons.has(s.value)
                    ? 'bg-amber-50 text-amber-800 border-amber-200'
                    : 'bg-white text-zinc-700 border-zinc-200',
                ]"
              >
                {{ s.label }}
              </button>
            </div>
          </div>

          <p
            v-if="errorMessage"
            class="mt-3 text-sm text-rose-600"
            role="alert"
          >
            {{ errorMessage }}
          </p>
        </div>

        <div class="px-5 pb-5 pt-3 flex gap-3 border-t border-zinc-100">
          <button
            type="button"
            @click="emit('cancel')"
            class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-sm"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="!canSubmit"
            @click="onSubmit"
            class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-sm font-medium
                   disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {{ submitting ? "保存中…" : "创建" }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>