<script setup lang="ts">
/**
 * PublishConfirmModal (issue 12.2, user story 51).
 *
 * Confirmation gate before sending POST /outfits/{id}/publish. The
 * action is reversible (unpublish removes the outfit from the
 * plaza) but a copy, once made, is independent of the source —
 * callers see this warning so they make an informed choice.
 *
 * This component is dumb on purpose (matches SaveAsOutfitModal): it
 * owns no state, just renders the warning text and forwards
 * `confirm` / `cancel`. The parent owns the actual fetch + toast +
 * toggle state.
 */
defineProps<{
  open: boolean;
  submitting: boolean;
}>();

const emit = defineEmits<{
  (e: "cancel"): void;
  (e: "confirm"): void;
}>();

function onBackdropClick(e: MouseEvent) {
  // Only close on backdrop itself, not when the sheet swallows the
  // click. Matches the SaveAsOutfitModal pattern.
  if (e.target === e.currentTarget) emit("cancel");
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && !e.defaultPrevented) emit("cancel");
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-40 bg-black/40 flex items-end justify-center"
      role="dialog"
      aria-modal="true"
      aria-labelledby="publish-confirm-title"
      @click="onBackdropClick"
      @keydown="onKeydown"
    >
      <div
        class="w-[390px] max-w-full bg-white rounded-t-3xl shadow-xl
               max-h-[90vh] flex flex-col overflow-hidden"
      >
        <!-- Drag handle for affordance; non-functional (matches
             SaveAsOutfitModal). -->
        <div class="pt-2 pb-1 flex justify-center">
          <span class="w-10 h-1 rounded-full bg-zinc-200"></span>
        </div>

        <div class="px-5 pb-2 flex items-center">
          <h2 id="publish-confirm-title" class="text-base font-semibold flex-1">
            公开到灵感广场?
          </h2>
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
          <p class="text-xs text-zinc-500">
            将创建 1 个灵感广场条目
          </p>

          <!-- Warning body. Three short paragraphs so a quick
               glance catches the key constraint (the second line is
               the irreversible one). -->
          <div class="mt-3 space-y-2 text-sm text-zinc-700 leading-relaxed">
            <p>
              公开后,其他用户可以在灵感广场看到这套搭配,并可以复制到你自己的衣橱。
            </p>
            <p>
              一旦被复制,原作者后续修改不会影响已复制的版本。
            </p>
            <p>
              收回操作可让搭配从广场下架,已被复制的版本仍保留。
            </p>
          </div>
        </div>

        <div class="px-5 pb-5 pt-3 flex gap-3 border-t border-zinc-100">
          <button
            type="button"
            @click="emit('cancel')"
            :disabled="submitting"
            class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-sm
                   disabled:opacity-50"
          >
            取消
          </button>
          <button
            type="button"
            :disabled="submitting"
            @click="emit('confirm')"
            class="flex-1 py-3 rounded-2xl bg-emerald-600 text-white text-sm font-medium
                   disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {{ submitting ? "公开中…" : "确认公开" }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>