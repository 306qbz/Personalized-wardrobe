<script setup lang="ts">
/**
 * Mobile-frame wrapper: renders content in a 390x844 phone-sized window,
 * centred on a neutral background. Useful for previewing mobile layouts on
 * desktop, and matches the look established in the wardrobe-input UI prototype.
 *
 * TabBar (UX 审计 P1-B3):当当前 route 是 auth 路由(meta.requiresAuth)
 * 时,在底部渲染 <TabBar /> 作为子页之间快速切换的入口。
 * guest 路由(登录/注册/忘记密码/重置)不渲染。
 */
import { computed } from "vue";
import { useRoute } from "vue-router";
import TabBar from "@/components/TabBar.vue";

defineProps<{ maxWidth?: string }>();

const route = useRoute();
const showTabBar = computed(() => route.meta?.requiresAuth === true);
</script>

<template>
  <div class="min-h-screen w-full flex flex-col items-center justify-start bg-zinc-100 py-6">
    <div
      class="w-[390px] h-[844px] bg-white rounded-[36px] shadow-2xl border border-zinc-200
             overflow-hidden flex flex-col relative"
      :style="{ maxWidth: maxWidth }"
    >
      <slot />
      <TabBar v-if="showTabBar" />
    </div>
  </div>
</template>
