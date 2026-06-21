<script setup lang="ts">
/**
 * WearHistoryView (issue 06 + 11.2): wear-record timeline with two tabs.
 *
 * The view is a tab switcher:
 *   - **日历** (default) — month grid, day cells show the first outfit
 *     from that day's wear records. The grid always renders the full
 *     month (28-31 cells); empty days just show the date number.
 *   - **列表** — date-desc list of every wear record (the 06 layout),
 *     grouped by date with a 2×2 thumbnail grid per record.
 *
 * Month navigation (calendar tab):
 *   - ‹ goes to the previous month
 *   - › goes to the next month; disabled at the current month (no
 *     future-only browsing — the empty future would be visually noisy
 *     and the data isn't useful yet)
 *   - tapping the month label cycles back to the current month
 *
 * Per ADR-0001, wear records survive the soft-delete of the underlying
 * outfit / items, so the view handles:
 *   - outfit soft-deleted → render "该搭配已删除" with no thumbnails
 *   - one or more items soft-deleted → render "该衣物已删除" placeholder
 *     in the corresponding thumbnail slot
 *
 * The "保存为搭配" button (issue 11.4) lives on each list-tab row; the
 * month grid intentionally omits it because the modal needs a full
 * form that doesn't fit in a cell. Adding it to the grid is a follow-up.
 */
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";
import { useWearStore, type CalendarDay, type Season, type WearRecord } from "@/stores/wear";
import { useWardrobeStore } from "@/stores/wardrobe";
import { useOutfitStore } from "@/stores/outfit";
import { useToastStore } from "@/stores/toast";
import PhoneFrame from "@/components/PhoneFrame.vue";
import SaveAsOutfitModal from "@/components/SaveAsOutfitModal.vue";

const wearStore = useWearStore();
const wardrobeStore = useWardrobeStore();
const outfitStore = useOutfitStore();
const toast = useToastStore();
const router = useRouter();

// Tab state. Default is calendar (issue 11.2 AC: "首次进入 /wear/history
// 默认显示月历 tab"). The tab is session-scoped, not URL-stored —
// refreshing always lands on calendar, which is the new feature's
// primary surface.
const tab = ref<"calendar" | "list">("calendar");

// Month navigation. `currentMonth` is YYYY-MM in canonical form.
function todayMonth(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}
const currentMonth = ref<string>(todayMonth());
const isAtCurrentMonth = computed(() => currentMonth.value === todayMonth());

function shiftMonth(delta: number): void {
  const [y, m] = currentMonth.value.split("-").map(Number);
  // `Date(y, m-1+delta, 1)` normalises overflow (e.g. month -1 → Dec of
  // previous year), which is exactly what we want.
  const d = new Date(y, m - 1 + delta, 1);
  currentMonth.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function jumpToCurrentMonth(): void {
  currentMonth.value = todayMonth();
}

onMounted(async () => {
  // Always need confirmed items to render thumbnails (both tabs use
  // them). The list fetch is required for the list tab; the calendar
  // fetch is for the calendar tab. We fire all in parallel — none
  // depends on another. `fetchMyOccasions` is needed so the
  // "保存为搭配" modal (issue 11.4) has the occasion chip list ready.
  await Promise.all([
    wearStore.fetchHistory(),
    wearStore.fetchCalendar(currentMonth.value),
    wardrobeStore.fetchItems({ status: "confirmed" }),
    outfitStore.fetchMyOccasions(),
  ]);
});

// Refetch the calendar whenever the month changes. The fetch is a noop
// when navigating back to the same month (cheap — server caches the
// response shape and the response is small).
watch(currentMonth, async (newMonth) => {
  await wearStore.fetchCalendar(newMonth);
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

const DELETED_NAME = "该搭配已删除";
const DELETED_SLOT = "该衣物已删除";

function firstFour(r: WearRecord) {
  // Up to 4 items, with a parallel array of { url, deleted, name }.
  // For deleted items the image is unavailable — the UI shows a "该衣物
  // 已删除" placeholder in the slot.
  //
  // UX 审计 P2 B4:previously we padded to 4 slots so the 2x2 grid
  // always rendered. The padding slot showed a "?" placeholder, which
  // the audit found confusing — "is this image broken, did the item
  // get deleted, or is it just missing?". Now we only return the
  // slots that have a real item; the 2x2 grid still renders (it has
  // `aspect-square`), but empty cells are simply absent. Soft-deleted
  // items keep their "该衣物已删除" placeholder, so the two states
  // are visually distinct.
  const out: { id: string; url: string | null; name: string | null; deleted: boolean }[] = [];
  for (let i = 0; i < Math.min(4, r.outfit_item_ids.length); i++) {
    const id = r.outfit_item_ids[i];
    const deleted = r.outfit_item_deleted[i];
    const it = itemsById.value.get(id);
    out.push({
      id,
      url: !deleted && it ? imageSrc(it.image_url) : null,
      name: it?.name ?? null,
      deleted,
    });
  }
  return out;
}

function moreCount(r: WearRecord): number {
  return Math.max(0, r.outfit_item_ids.length - 4);
}

const isOutfitDeleted = (r: WearRecord) => r.outfit_name === DELETED_NAME;

const CN_WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

function formatDate(iso: string): string {
  // "2025-11-09" → "11月09日 周日"
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  return `${String(m).padStart(2, "0")}月${String(d).padStart(2, "0")}日 周${CN_WEEKDAYS[dt.getDay()]}`;
}

const groupedByDate = computed(() => {
  // Group records by date so we can show "3 件穿搭 on 11月09日" style headers.
  // Same date may have multiple records; we keep the list order (already
  // date desc) within each group.
  const groups: { date: string; records: WearRecord[] }[] = [];
  for (const r of wearStore.records) {
    const last = groups[groups.length - 1];
    if (last && last.date === r.date) last.records.push(r);
    else groups.push({ date: r.date, records: [r] });
  }
  return groups;
});

// ---------- calendar grid (issue 11.2) ----------

interface CalendarCell {
  date: string | null;     // null for the leading blank cells before day 1
  dayNum: number | null;
  isToday: boolean;
  record: WearRecord | null;  // first record of that day (or null)
  recordCount: number;
}

const todayISO = computed(() => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
});

// ---------- "保存为搭配" modal (issue 11.4, user story 43) ----------

// `modalRecord` is non-null when the bottom-sheet is open. We also
// keep `submitting` and `modalError` in the parent (not the modal) so
// re-opening the modal for a different record starts fresh.
const modalRecord = ref<WearRecord | null>(null);
const submitting = ref(false);
const modalError = ref<string | null>(null);

function openSaveModal(r: WearRecord): void {
  // Defensive: only open for live outfits. The button isn't rendered
  // for soft-deleted rows, but a stale closure shouldn't bypass that.
  if (isOutfitDeleted(r)) return;
  modalRecord.value = r;
  modalError.value = null;
}

function closeSaveModal(): void {
  modalRecord.value = null;
  modalError.value = null;
}

const modalItemCount = computed(() => {
  const r = modalRecord.value;
  if (!r) return 0;
  // The source outfit's item_ids, minus any soft-deleted items (which
  // the server-side POST will reject — but counting them is the more
  // honest preview of "what you'd be saving").
  return r.outfit_item_ids.length;
});

async function onModalSubmit(payload: { name: string; occasion: string; seasons: Season[] }): Promise<void> {
  const r = modalRecord.value;
  if (!r) return;
  submitting.value = true;
  modalError.value = null;
  const created = await outfitStore.fromWearRecord(r.id, payload);
  submitting.value = false;
  if (!created) {
    // Translate backend detail into a user-friendly message. The 404
    // path is the common one (record was deleted between mount and
    // click); 400 happens when a referenced item was soft-deleted.
    const raw = outfitStore.error ?? "保存失败";
    if (/not found|记录不存在/i.test(raw)) {
      modalError.value = "记录不存在或已被删除";
    } else if (/item_ids/i.test(raw)) {
      modalError.value = "搭配中的部分衣物已被删除,请刷新后重试";
    } else {
      modalError.value = raw;
    }
    toast.show(modalError.value, "error");
    return;
  }
  toast.show("已保存为搭配", "success");
  // Navigate into the freshly-created outfit's edit page so the user
  // can tweak it (or just confirm + back out). The modal stays out
  // of the way — close before routing.
  closeSaveModal();
  router.push({ name: "outfit-edit", params: { id: created.id } });
}

const calendarCells = computed<CalendarCell[]>(() => {
  const cells: CalendarCell[] = [];
  const month = wearStore.calendar;
  if (!month || month.month !== currentMonth.value) {
    // No data yet, or data is for a different month (e.g. switching
    // mid-fetch). Render an empty grid so the layout doesn't jump.
    const [y, m] = currentMonth.value.split("-").map(Number);
    const firstDow = new Date(y, m - 1, 1).getDay();
    for (let i = 0; i < firstDow; i++) cells.push({ date: null, dayNum: null, isToday: false, record: null, recordCount: 0 });
    return cells;
  }

  const [y, m] = currentMonth.value.split("-").map(Number);
  // JS: Sun=0 … Sat=6. This matches the `CN_WEEKDAYS` header order
  // (日 一 二 三 四 五 六), so the first-day offset is exact.
  const firstDow = new Date(y, m - 1, 1).getDay();

  // Leading blanks.
  for (let i = 0; i < firstDow; i++) {
    cells.push({ date: null, dayNum: null, isToday: false, record: null, recordCount: 0 });
  }
  // One cell per day in the response. `month.days` always contains
  // one entry per day in the month (issue 11.1 backend contract),
  // so iterating in order gives us the grid.
  for (const d of month.days) {
    cells.push({
      date: d.date,
      dayNum: Number(d.date.split("-")[2]),
      isToday: d.date === todayISO.value,
      record: d.records[0] ?? null,
      recordCount: d.records.length,
    });
  }
  return cells;
});

const monthLabel = computed(() => {
  const [y, m] = currentMonth.value.split("-").map(Number);
  return `${y}年${m}月`;
});

/** Resolve the first available (non-deleted) image URL for a cell's
 *  first record. Cells are too small for a 2×2 grid, so we render one
 *  image full-bleed; if every item in the outfit is deleted, we fall
 *  back to the placeholder text. Returns null when no thumbnail is
 *  available. */
function cellThumbUrl(rec: WearRecord | null): string | null {
  if (!rec) return null;
  for (let i = 0; i < rec.outfit_item_ids.length; i++) {
    if (rec.outfit_item_deleted[i]) continue;
    const it = itemsById.value.get(rec.outfit_item_ids[i]);
    if (it) return imageSrc(it.image_url);
  }
  return null;
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center justify-between">
      <h1 class="text-xl font-semibold">穿着历史</h1>
      <div class="flex items-center gap-3">
        <RouterLink :to="{ name: 'wear-today' }" class="text-xs text-zinc-500">今天穿了</RouterLink>
        <RouterLink :to="{ name: 'home' }" class="text-xs text-zinc-500">返回</RouterLink>
      </div>
    </div>

    <!-- Tab switcher. The active tab gets a black underline; the
         inactive is muted text. Tap area is generous (h-9) for
         mobile. -->
    <div class="px-5 flex gap-6 border-b border-zinc-200">
      <button
        type="button"
        @click="tab = 'calendar'"
        :class="[
          'h-9 text-[15px] font-medium -mb-px border-b-2',
          tab === 'calendar'
            ? 'border-zinc-900 text-zinc-900'
            : 'border-transparent text-zinc-400',
        ]"
      >
        日历
      </button>
      <button
        type="button"
        @click="tab = 'list'"
        :class="[
          'h-9 text-[15px] font-medium -mb-px border-b-2',
          tab === 'list'
            ? 'border-zinc-900 text-zinc-900'
            : 'border-transparent text-zinc-400',
        ]"
      >
        列表
      </button>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <p v-if="wearStore.error" class="mt-3 text-[15px] text-rose-600">{{ wearStore.error }}</p>

      <!-- ===== Calendar tab ===== -->
      <div v-if="tab === 'calendar'">
        <!-- Month nav: ‹ label ›. The › button is disabled when we're
             already at the current month (no future-month browsing). -->
        <div class="mt-3 flex items-center justify-between">
          <button
            type="button"
            @click="shiftMonth(-1)"
            class="w-8 h-8 inline-flex items-center justify-center rounded-full text-zinc-500 hover:bg-zinc-100"
            aria-label="上一月"
          >
            ‹
          </button>
          <button
            type="button"
            @click="jumpToCurrentMonth"
            :class="[
              'text-[15px] font-medium',
              isAtCurrentMonth ? 'text-zinc-900' : 'text-zinc-500 underline-offset-2 hover:underline',
            ]"
          >
            {{ monthLabel }}
          </button>
          <button
            type="button"
            @click="shiftMonth(1)"
            :disabled="isAtCurrentMonth"
            :class="[
              'w-8 h-8 inline-flex items-center justify-center rounded-full',
              isAtCurrentMonth
                ? 'text-zinc-200 cursor-not-allowed'
                : 'text-zinc-500 hover:bg-zinc-100',
            ]"
            aria-label="下一月"
          >
            ›
          </button>
        </div>

        <!-- Weekday header. Sun-first to match the JS Date.getDay()
             convention used in `calendarCells`. -->
        <div class="mt-3 grid grid-cols-7 gap-1 text-center text-[10px] text-zinc-400">
          <span v-for="d in CN_WEEKDAYS" :key="d">{{ d }}</span>
        </div>

        <!-- Loading skeleton: a fixed 6-row grid of dim placeholders so
             the layout doesn't jump while the month is being fetched. -->
        <div v-if="wearStore.loadingCalendar" class="mt-1 grid grid-cols-7 gap-1">
          <div v-for="i in 42" :key="i" class="aspect-square rounded-md bg-zinc-100"></div>
        </div>

        <!-- Empty month (no records yet OR a different month). Renders
             the date numbers only — no thumbnails. -->
        <div v-else class="mt-1 grid grid-cols-7 gap-1">
          <div
            v-for="(cell, i) in calendarCells"
            :key="i"
            :class="[
              'aspect-square rounded-md ring-1 ring-zinc-100 p-1 flex flex-col',
              cell.date ? 'bg-white' : 'bg-transparent ring-transparent',
            ]"
          >
            <div v-if="cell.dayNum !== null" class="flex items-baseline justify-between">
              <span
                :class="[
                  'text-[11px] font-medium',
                  cell.isToday ? 'text-zinc-900' : 'text-zinc-500',
                ]"
              >
                {{ cell.dayNum }}
              </span>
              <span
                v-if="cell.recordCount > 1"
                class="text-[9px] text-zinc-400"
              >+{{ cell.recordCount - 1 }}</span>
            </div>
            <!-- Thumbnails for the day's first record. The cell is too
                 small for a 2×2 grid, so we render the first available
                 item image full-bleed; if every item is deleted, we
                 fall back to the placeholder text. -->
            <div
              v-if="cell.record"
              class="flex-1 mt-0.5 rounded-sm bg-zinc-100 overflow-hidden relative"
            >
              <img
                v-if="cellThumbUrl(cell.record)"
                :src="cellThumbUrl(cell.record)!"
                alt="衣物"
                class="absolute inset-0 w-full h-full object-cover"
              />
              <div
                v-else
                class="w-full h-full flex items-center justify-center text-[8px] text-zinc-400 px-1 text-center"
              >
                {{ isOutfitDeleted(cell.record) ? "已删除" : DELETED_SLOT }}
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- ===== List tab ===== -->
      <div v-else>
        <p v-if="wearStore.loading" class="mt-6 text-center text-[15px] text-zinc-400">加载中…</p>

        <div
          v-else-if="wearStore.records.length === 0"
          class="mt-10 text-center text-[15px] text-zinc-400"
        >
          还没有穿着记录
          <div class="mt-4">
            <RouterLink
              :to="{ name: 'wear-today' }"
              class="inline-block px-4 py-2 rounded-xl bg-zinc-900 text-white text-[15px]"
            >
              标记今天穿了
            </RouterLink>
          </div>
        </div>

        <div v-else class="mt-3 flex flex-col gap-5">
          <section v-for="g in groupedByDate" :key="g.date">
            <h2 class="text-xs font-medium text-zinc-500">{{ formatDate(g.date) }}</h2>
            <ul class="mt-2 flex flex-col gap-2">
              <li
                v-for="r in g.records"
                :key="r.id"
                class="rounded-2xl overflow-hidden bg-zinc-50 ring-1 ring-zinc-200"
              >
                <div class="p-3 flex items-start gap-2">
                  <div class="flex-1 min-w-0">
                    <p
                      class="text-[15px] font-medium truncate"
                      :class="isOutfitDeleted(r) ? 'text-zinc-400 italic' : 'text-zinc-900'"
                    >
                      {{ r.outfit_name }}
                    </p>
                    <p
                      v-if="isOutfitDeleted(r)"
                      class="text-[10px] text-zinc-400 mt-0.5"
                    >
                      该搭配已删除,记录保留为 id 引用
                    </p>
                  </div>
                  <!-- Issue 11.4: "保存为搭配" — only for live outfits
                       (a soft-deleted source has no items to clone).
                       The button is the entry point into the
                       SaveAsOutfitModal; submitting navigates into
                       the new outfit's edit page. -->
                  <button
                    v-if="!isOutfitDeleted(r)"
                    type="button"
                    @click="openSaveModal(r)"
                    class="shrink-0 px-2.5 py-1 rounded-full bg-zinc-900 text-white text-[11px]"
                  >
                    保存为搭配
                  </button>
                </div>

                <!-- 2x2 thumbnail grid (only render if the outfit is alive).
                     UX 审计 P2 B4:only real item cells render — no "?"
                     placeholder for the missing 4th slot.
                     UX 审计 P3 优化 8:深色衣物时加一道 inset ring,
                     防止 cell 全黑与周围背景融在一起。 -->
                <div
                  v-if="!isOutfitDeleted(r)"
                  class="relative grid grid-cols-2 gap-px bg-zinc-200 aspect-square"
                >
                  <div
                    v-for="(slot, i) in firstFour(r)"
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
                      class="w-full h-full flex items-center justify-center text-[10px] text-zinc-400 text-center px-1"
                    >
                      {{ DELETED_SLOT }}
                    </div>
                  </div>
                  <div
                    v-if="moreCount(r) > 0"
                    class="absolute right-2 top-2 px-2 py-0.5 rounded-full bg-black/60 text-white text-[10px]"
                  >
                    +{{ moreCount(r) }}
                  </div>
                </div>
              </li>
            </ul>
          </section>
        </div>
      </div>
    </div>

    <!-- Issue 11.4: "保存为搭配" bottom sheet. Rendered via Teleport
         inside the modal itself; we just gate visibility here on a
         non-null `modalRecord`. -->
    <SaveAsOutfitModal
      v-if="modalRecord"
      :wear-record="modalRecord"
      :item-count="modalItemCount"
      :submitting="submitting"
      :error-message="modalError"
      @submit="onModalSubmit"
      @cancel="closeSaveModal"
    />
  </PhoneFrame>
</template>