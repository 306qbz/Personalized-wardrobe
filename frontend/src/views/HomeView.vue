<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useAuthStore } from "@/stores/auth";
import { useInboxStore } from "@/stores/inbox";
import { useWardrobeStore } from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const auth = useAuthStore();
const inboxStore = useInboxStore();
const wardrobeStore = useWardrobeStore();

// UX 审计 P1 优化 2:首页引导。衣橱<3 件时,新用户连 1 套基础搭配
// (上装+下装+鞋)都凑不出来。提示他们去录入,并降级灵感广场卡片的
// emerald 强调(避免暗示"先去逛别人的搭配",而自己衣橱是空的)。
const wardrobeCount = computed(() => wardrobeStore.items.length);
const showOnboardingCta = computed(
  () => !wardrobeStore.loading && wardrobeCount.value > 0 && wardrobeCount.value < 3,
);
const showEmptyCta = computed(
  () => !wardrobeStore.loading && wardrobeCount.value === 0,
);
const plazaIsLocked = computed(() => wardrobeCount.value < 3);

onMounted(async () => {
  // Issue 10: refresh the inbox on mount so the bell badge is
  // up-to-date. The /me/inbox handler also runs the weather check
  // (10.2), so this single fetch covers both "show unread count" and
  // "did the temperature swing while I was away?".
  await Promise.all([
    inboxStore.fetchInbox(),
    wardrobeStore.fetchItems({ status: "confirmed" }),
  ]);
});
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center justify-between gap-3">
      <h1 class="text-xl font-semibold">首页</h1>
      <div class="flex items-center gap-3">
        <!-- Issue 10: bell icon with unread badge. The badge only
             shows when unread_count > 0; the absolute positioning
             is relative to the wrapping span so the dot sits at
             the top-right of the glyph. -->
        <RouterLink
          :to="{ name: 'inbox' }"
          class="relative inline-flex items-center justify-center w-8 h-8 -mr-1"
          aria-label="消息中心"
        >
          <span class="text-base" aria-hidden="true">🔔</span>
          <span
            v-if="inboxStore.hasUnread"
            class="absolute top-0 right-0 min-w-[16px] h-4 px-1 rounded-full bg-rose-500 text-white text-[10px] font-medium flex items-center justify-center"
          >
            {{ inboxStore.unreadCount > 9 ? "9+" : inboxStore.unreadCount }}
          </span>
        </RouterLink>
        <RouterLink :to="{ name: 'account' }" class="text-xs text-zinc-500">账号</RouterLink>
      </div>
    </div>

    <div class="flex-1 px-5 flex flex-col gap-3 pt-3">
      <!-- UX 审计 P1 优化 2:空衣橱/新用户 CTA。
           完全空衣橱走 wardrobe 页面自带的"拍照录入第一件"。
           1-2 件时,这里提醒用户再录入 N 件可凑齐基础搭配。 -->
      <div
        v-if="showEmptyCta"
        class="block p-4 rounded-2xl bg-amber-50 ring-1 ring-amber-200"
      >
        <p class="text-base font-medium text-amber-900">衣橱还是空的</p>
        <p class="mt-1 text-xs text-amber-800">录入衣物后,推荐和搭配都能用起来。</p>
        <RouterLink
          :to="{ name: 'quick-add-clothing' }"
          class="mt-3 inline-block px-4 py-2 rounded-xl bg-amber-600 text-white text-xs font-medium"
        >
          拍照录入第一件 →
        </RouterLink>
      </div>

      <div
        v-else-if="showOnboardingCta"
        class="block p-4 rounded-2xl bg-amber-50 ring-1 ring-amber-200"
      >
        <p class="text-base font-medium text-amber-900">再录入 {{ 3 - wardrobeCount }} 件衣物,推荐会更准</p>
        <p class="mt-1 text-xs text-amber-800">至少 1 件上装 + 1 件下装 + 1 双鞋,基础搭配就齐了。</p>
        <RouterLink
          :to="{ name: 'add-clothing' }"
          class="mt-3 inline-block px-4 py-2 rounded-xl bg-amber-600 text-white text-xs font-medium"
        >
          去录入 →
        </RouterLink>
      </div>

      <!-- Issue 13.2: 灵感广场 entry. Emerald accent so it visually
           separates from the user's-own data (zinc) — the plaza is
           other-people's content, surfaced prominently as a feature.
           UX 审计 P1 优化 2:< 3 件时降级为 zinc + "先录入衣物"角标,
           避免暗示"先去逛别人的搭配"而自己衣橱是空的。 -->
      <RouterLink
        :to="{ name: 'plaza' }"
        :class="[
          'block p-4 rounded-2xl ring-1',
          plazaIsLocked
            ? 'bg-zinc-50 ring-zinc-200'
            : 'bg-emerald-50 ring-emerald-200',
        ]"
      >
        <div class="flex items-center justify-between">
          <p
            :class="[
              'text-base font-medium',
              plazaIsLocked ? 'text-zinc-900' : 'text-emerald-900',
            ]"
          >灵感广场 →</p>
          <span
            v-if="plazaIsLocked"
            class="text-[10px] px-2 py-0.5 rounded-full bg-zinc-200 text-zinc-600"
          >先录入衣物</span>
        </div>
        <p
          :class="[
            'mt-1 text-xs',
            plazaIsLocked ? 'text-zinc-500' : 'text-emerald-700',
          ]"
        >看公开的搭配,复制到自己衣橱。</p>
      </RouterLink>

      <RouterLink
        :to="{ name: 'wardrobe' }"
        class="block p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200"
      >
        <p class="text-base font-medium text-zinc-900">我的衣橱 →</p>
        <p class="mt-1 text-xs text-zinc-500">浏览、筛选、录入衣物。</p>
      </RouterLink>

      <RouterLink
        :to="{ name: 'outfits' }"
        class="block p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200"
      >
        <p class="text-base font-medium text-zinc-900">我的搭配 →</p>
        <p class="mt-1 text-xs text-zinc-500">创建、编辑、保存你的搭配组合。</p>
      </RouterLink>

      <RouterLink
        :to="{ name: 'recommend' }"
        class="block p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200"
      >
        <p class="text-base font-medium text-zinc-900">今天穿什么 →</p>
        <p class="mt-1 text-xs text-zinc-500">根据场合、天气、穿着历史给你 Top-5。</p>
      </RouterLink>

      <RouterLink
        :to="{ name: 'wear-today' }"
        class="block p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200"
      >
        <p class="text-base font-medium text-zinc-900">今天穿了 →</p>
        <p class="mt-1 text-xs text-zinc-500">标记今天的穿着,沉淀到历史。</p>
      </RouterLink>

      <RouterLink
        :to="{ name: 'wear-history' }"
        class="block p-4 rounded-2xl bg-zinc-50 ring-1 ring-zinc-200"
      >
        <p class="text-base font-medium text-zinc-900">穿着历史 →</p>
        <p class="mt-1 text-xs text-zinc-500">按日期回顾你穿过的搭配。</p>
      </RouterLink>

      <p class="text-xs text-zinc-400 text-center mt-4">已登录为 {{ auth.user?.email }}</p>
    </div>
  </PhoneFrame>
</template>
