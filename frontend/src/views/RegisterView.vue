<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "@/stores/auth";
import PhoneFrame from "@/components/PhoneFrame.vue";

const auth = useAuthStore();
const router = useRouter();

const email = ref("");
const password = ref("");
const confirm = ref("");

const localError = ref<string | null>(null);

async function onSubmit() {
  localError.value = null;
  if (password.value !== confirm.value) {
    localError.value = "两次输入的密码不一致";
    return;
  }
  const ok = await auth.register(email.value, password.value);
  if (ok) router.push("/");
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-6 pt-6 flex-1 flex flex-col">
      <h1 class="text-2xl font-semibold">注册</h1>
      <p class="mt-1 text-[15px] text-zinc-500">建立你的衣橱,从录入第一件衣物开始。</p>

      <form @submit.prevent="onSubmit" class="mt-8 flex flex-col gap-4">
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
        <label class="flex flex-col gap-1">
          <span class="text-xs text-zinc-500">密码</span>
          <input
            v-model="password"
            type="password"
            required
            autocomplete="new-password"
            minlength="8"
            class="px-3 py-2.5 rounded-xl border border-zinc-300 outline-none
                   focus:border-zinc-900 text-[15px]"
            placeholder="至少 8 位"
          />
        </label>
        <label class="flex flex-col gap-1">
          <span class="text-xs text-zinc-500">确认密码</span>
          <input
            v-model="confirm"
            type="password"
            required
            autocomplete="new-password"
            minlength="8"
            class="px-3 py-2.5 rounded-xl border border-zinc-300 outline-none
                   focus:border-zinc-900 text-[15px]"
            placeholder="再输入一次"
          />
        </label>

        <p v-if="localError" class="text-[15px] text-rose-600">{{ localError }}</p>
        <p v-if="auth.error" class="text-[15px] text-rose-600">{{ auth.error }}</p>

        <button
          type="submit"
          :disabled="auth.loading"
          class="mt-2 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
                 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {{ auth.loading ? "创建中…" : "创建账号" }}
        </button>
      </form>

      <div class="mt-auto pb-8 text-[15px] text-center">
        <RouterLink :to="{ name: 'login' }" class="text-zinc-500">已有账号?去登录</RouterLink>
      </div>
    </div>
  </PhoneFrame>
</template>
