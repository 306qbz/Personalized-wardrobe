<script setup lang="ts">
import { ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "@/stores/auth";
import { api, refreshCsrf } from "@/api/client";
import PhoneFrame from "@/components/PhoneFrame.vue";

const auth = useAuthStore();
const router = useRouter();

// Local copy of the toggle so the switch flips instantly; we only
// revert + show an error if the PATCH fails. This is a common
// optimistic-UI pattern — the alternative (disable the switch while
// in-flight) feels sluggish for a one-field update.
const weatherAlertEnabled = ref(auth.user?.weather_alert_enabled ?? true);
const saving = ref(false);
const saveError = ref<string | null>(null);

// If the user record changes (e.g. login from a different device
// overwrites `auth.user`), mirror the new value into the local ref.
watch(
  () => auth.user?.weather_alert_enabled,
  (v) => {
    if (typeof v === "boolean") weatherAlertEnabled.value = v;
  },
);

async function onToggle() {
  // The checkbox's @change already flipped the ref; we just need to
  // persist it. Snapshot the target value so a quick second toggle
  // doesn't race.
  const target = weatherAlertEnabled.value;
  saving.value = true;
  saveError.value = null;
  try {
    await refreshCsrf();
    const res = await api.patch<{ weather_alert_enabled: boolean }>(
      "/me/settings",
      { weather_alert_enabled: target },
    );
    // Sync back into the auth user so other views (and a refresh
    // of this one) see the new value.
    if (auth.user) {
      auth.user = { ...auth.user, weather_alert_enabled: res.data.weather_alert_enabled };
    }
  } catch (e: any) {
    // Revert on failure.
    weatherAlertEnabled.value = !target;
    const detail = e?.response?.data?.detail;
    saveError.value = typeof detail === "string" ? detail : "保存失败,请重试";
  } finally {
    saving.value = false;
  }
}

async function onLogout() {
  await auth.logout();
  router.push({ name: "login" });
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <RouterLink :to="{ name: 'home' }" class="text-[15px] text-zinc-500">‹ 返回</RouterLink>
      <h1 class="text-xl font-semibold flex-1 text-center">账号</h1>
      <span class="w-12"></span>
    </div>

    <div class="flex-1 px-5 flex flex-col">
      <div class="mt-4 p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200">
        <p class="text-xs text-zinc-500">邮箱</p>
        <p class="mt-1 text-[15px] font-medium text-zinc-900">{{ auth.user?.email }}</p>
      </div>

      <!-- Issue 10: weather-alert toggle. The whole row is the
           click target so the user doesn't have to land exactly on
           the small switch. -->
      <label
        class="mt-3 p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200 flex items-start gap-3 cursor-pointer"
      >
        <input
          v-model="weatherAlertEnabled"
          type="checkbox"
          class="mt-1 w-5 h-5 accent-zinc-900"
          :disabled="saving"
          @change="onToggle"
        />
        <div class="flex-1">
          <p class="text-[15px] font-medium text-zinc-900">天气突变提醒</p>
          <p class="mt-0.5 text-xs text-zinc-500">
            降温或升温 ≥ 8°C 时,在消息中心提醒你。
          </p>
          <p v-if="saveError" class="mt-1 text-[11px] text-rose-600">
            {{ saveError }}
          </p>
        </div>
      </label>

      <button
        @click="onLogout"
        class="mt-6 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-[15px] font-medium"
      >
        退出登录
      </button>
    </div>
  </PhoneFrame>
</template>
