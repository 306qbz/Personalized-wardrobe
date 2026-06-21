<script setup lang="ts">
import { ref } from "vue";
import { useAuthStore } from "@/stores/auth";
import PhoneFrame from "@/components/PhoneFrame.vue";

const auth = useAuthStore();
const email = ref("");
const submitted = ref(false);
const localError = ref<string | null>(null);

async function onSubmit() {
  localError.value = null;
  try {
    await auth.requestPasswordReset(email.value);
    submitted.value = true;
  } catch (e: any) {
    localError.value = e?.message ?? "请求失败";
  }
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-6 pt-6 flex-1 flex flex-col">
      <h1 class="text-2xl font-semibold">忘记密码</h1>
      <p class="mt-1 text-[15px] text-zinc-500">
        输入注册邮箱,我们会发送重置链接。
      </p>

      <form v-if="!submitted" @submit.prevent="onSubmit" class="mt-8 flex flex-col gap-4">
        <label class="flex flex-col gap-1">
          <span class="text-xs text-zinc-500">邮箱</span>
          <input
            v-model="email"
            type="email"
            required
            autocomplete="email"
            class="px-3 py-2.5 rounded-xl border border-zinc-300 outline-none
                   focus:border-zinc-900 text-[15px]"
            placeholder="请输入邮箱地址"
          />
        </label>
        <p v-if="localError" class="text-[15px] text-rose-600">{{ localError }}</p>
        <button
          type="submit"
          class="mt-2 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium"
        >
          发送重置链接
        </button>
      </form>

      <div v-else class="mt-8 p-4 rounded-2xl bg-emerald-50 ring-1 ring-emerald-200 text-[15px] text-emerald-800">
        如果该邮箱已注册,重置链接已经发出。请检查邮箱。
      </div>

      <div class="mt-auto pb-8 text-[15px] text-center">
        <RouterLink :to="{ name: 'login' }" class="text-zinc-500">返回登录</RouterLink>
      </div>
    </div>
  </PhoneFrame>
</template>
