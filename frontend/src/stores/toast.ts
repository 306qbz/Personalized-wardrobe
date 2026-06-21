/**
 * Tiny global toast store (issue 11.4).
 *
 * The codebase didn't have a toast utility before; this is a deliberately
 * minimal Pinia store so views can `toast.show("已保存", "success")`
 * without dragging in a UI library.
 *
 * Auto-dismisses after `DEFAULT_TIMEOUT_MS`. Re-calling `show` while a
 * toast is still on screen replaces it (resets the timer too) so
 * back-to-back success / error messages don't pile up.
 *
 * The companion `<ToastHost />` lives in `components/ToastHost.vue` and
 * is mounted once at the App level.
 */
import { defineStore } from "pinia";
import { ref } from "vue";

export type ToastType = "success" | "error";

const DEFAULT_TIMEOUT_MS = 2500;

export const useToastStore = defineStore("toast", () => {
  const message = ref<string | null>(null);
  const type = ref<ToastType>("success");

  let timer: ReturnType<typeof setTimeout> | null = null;

  function clearTimer() {
    if (timer !== null) {
      clearTimeout(timer);
      timer = null;
    }
  }

  function show(msg: string, t: ToastType = "success", timeoutMs = DEFAULT_TIMEOUT_MS): void {
    clearTimer();
    message.value = msg;
    type.value = t;
    timer = setTimeout(() => {
      message.value = null;
      timer = null;
    }, timeoutMs);
  }

  function dismiss(): void {
    clearTimer();
    message.value = null;
  }

  return { message, type, show, dismiss };
});