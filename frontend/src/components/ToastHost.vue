<script setup lang="ts">
/**
 * Global toast host (issue 11.4). Mounted once at App level so every
 * view can call `toast.show(...)` without worrying about where it
 * renders.
 *
 * Position: fixed bottom-center, above the mobile frame on desktop
 * (z-50) and inside the frame on mobile. The 16px horizontal margin
 * keeps it readable on a 390px viewport.
 *
 * Style: rounded pill with a coloured ring/bg matching `type`
 * (`success` → emerald, `error` → rose). Auto-fades out via the
 * store's timeout; we also support click-to-dismiss for accessibility.
 */
import { computed } from "vue";
import { useToastStore } from "@/stores/toast";

const toast = useToastStore();
const visible = computed(() => toast.message !== null);
const styleClass = computed(() =>
  toast.type === "error"
    ? "bg-rose-50 text-rose-800 ring-1 ring-rose-200"
    : "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200",
);
</script>

<template>
  <Transition
    enter-active-class="transition duration-200 ease-out"
    enter-from-class="opacity-0 translate-y-2"
    enter-to-class="opacity-100 translate-y-0"
    leave-active-class="transition duration-150 ease-in"
    leave-from-class="opacity-100"
    leave-to-class="opacity-0"
  >
    <div
      v-if="visible"
      :class="[
        'fixed bottom-6 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-full shadow-md text-sm font-medium max-w-[80vw]',
        styleClass,
      ]"
      role="status"
      @click="toast.dismiss()"
    >
      {{ toast.message }}
    </div>
  </Transition>
</template>