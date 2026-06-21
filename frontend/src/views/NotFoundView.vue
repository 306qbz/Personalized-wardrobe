<script setup lang="ts">
/**
 * 404 fallback (UX 审计 P2 B5).
 *
 * 之前 router 兜底是 `{ path: "/:pathMatch(.*)*", redirect: "/" }`,
 * 用户输错 URL 或点击失效链接会被静默重定向到首页,没有任何反馈。
 * 这个 view 在 onMounted 弹一个 toast "页面不存在,已回到首页"
 * 然后立刻跳到首页 —— toast 自身会持续 ~2.5s 浮在 <ToastHost>
 * 之上,跳转后仍然可见。
 *
 * template 不渲染有意义的 UI(跳转瞬时),PhoneFrame 兜个空白。
 */
import { onMounted } from "vue";
import { useRouter } from "vue-router";
import { useToastStore } from "@/stores/toast";
import PhoneFrame from "@/components/PhoneFrame.vue";

const router = useRouter();
const toast = useToastStore();

onMounted(() => {
  toast.show("页面不存在,已回到首页", "error", 1500);
  router.replace("/");
});
</script>

<template>
  <PhoneFrame>
    <div class="h-11" />
    <p class="mt-10 text-center text-[15px] text-zinc-400">页面不存在…</p>
  </PhoneFrame>
</template>
