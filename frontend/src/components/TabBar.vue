<script setup lang="ts">
/**
 * 移动端底部 TabBar(UX 审计 P1-B3)。
 *
 * 4 个入口:衣橱 / 搭配 / 推荐 / 我。固定在 PhoneFrame 底部,
 * 作为子页"返回"的快速切换替代。
 *
 * Active 状态:当前 route.name 与 tab.name 匹配时高亮(深色 + 加粗)。
 * 不渲染:guest 路由(登录/注册/忘记密码/重置密码)由 PhoneFrame 控制。
 */
import { useRoute, RouterLink } from "vue-router";
import { computed } from "vue";

interface TabSpec {
  name: string;
  label: string;
  icon: string;
}

const TABS: TabSpec[] = [
  { name: "wardrobe", label: "衣橱", icon: "👕" },
  { name: "outfits", label: "搭配", icon: "👔" },
  { name: "recommend", label: "推荐", icon: "🎯" },
  { name: "account", label: "我", icon: "👤" },
];

const route = useRoute();

/**
 * 匹配规则:tab 的 name 等于当前 route.name,或当前路由的
 * 某个 matched 记录 === tab.name(处理嵌套子路由,
 * 例如 /wardrobe/xxx/edit 仍高亮"衣橱"tab)。
 */
function isActive(tabName: string): boolean {
  if (route.name === tabName) return true;
  return route.matched.some((r) => r.name === tabName);
}
</script>

<template>
  <nav
    aria-label="主导航"
    class="flex-shrink-0 h-14 bg-white border-t border-zinc-200 flex items-stretch z-10"
  >
    <RouterLink
      v-for="t in TABS"
      :key="t.name"
      :to="{ name: t.name }"
      class="flex-1 flex flex-col items-center justify-center gap-0.5 transition-colors"
      :class="
        isActive(t.name)
          ? 'text-zinc-900'
          : 'text-zinc-400 active:text-zinc-600'
      "
      :aria-current="isActive(t.name) ? 'page' : undefined"
    >
      <span class="text-lg leading-none" aria-hidden="true">{{ t.icon }}</span>
      <span class="text-[10px] font-medium">{{ t.label }}</span>
    </RouterLink>
  </nav>
</template>
