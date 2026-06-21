<script setup lang="ts">
import { ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "@/stores/auth";
import PhoneFrame from "@/components/PhoneFrame.vue";

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();

const newPassword = ref("");
const confirm = ref("");
const localError = ref<string | null>(null);

const token = (route.query.token as string) ?? "";

async function onSubmit() {
  localError.value = null;
  if (!token) {
    localError.value = "链接无效,缺少 token";
    return;
  }
  if (newPassword.value !== confirm.value) {
    localError.value = "两次输入的密码不一致";
    return;
  }
  try {
    await auth.confirmPasswordReset(token, newPassword.value);
    router.push({ name: "login" });
  } catch (e: any) {
    localError.value = e?.message ?? "重置失败";
  }
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-6 pt-6 flex-1 flex flex-col">
      <h1 class="text-2xl font-semibold">重置密码</h1>
      <p class="mt-1 text-[15px] text-zinc-500">设置新密码(至少 8 位)。</p>

      <form @submit.prevent="onSubmit" class="mt-8 flex flex-col gap-4">
        <label class="flex flex-col gap-1">
          <span class="text-xs text-zinc-500">新密码</span>
          <input
            v-model="newPassword"
            type="password"
            required
            autocomplete="new-password"
            minlength="8"
            class="px-3 py-2.5 rounded-xl border border-zinc-300 outline-none
                   focus:border-zinc-900 text-[15px]"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-xs text-zinc-500">确认新密码</span>
          <input
            v-model="confirm"
            type="password"
            required
            autocomplete="new-password"
            minlength="8"
            class="px-3 py-2.5 rounded-xl border border-zinc-300 outline-none
                   focus:border-zinc-900 text-[15px]"
          />
        </label>
        <p v-if="localError" class="text-[15px] text-rose-600">{{ localError }}</p>
        <button
          type="submit"
          class="mt-2 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium"
        >
          提交新密码
        </button>
      </form>

      <div class="mt-auto pb-8 text-[15px] text-center">
        <RouterLink :to="{ name: 'login' }" class="text-zinc-500">返回登录</RouterLink>
      </div>
    </div>
  </PhoneFrame>
</template>
