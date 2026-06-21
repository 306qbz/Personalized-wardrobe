<script setup lang="ts">
/**
 * Photo-First entry (issue 03). The user picks a photo, we POST it to
 * /clothing-items/quick which creates a `pending` item and kicks off CV
 * in the background, then we route to the confirm screen.
 */
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useWardrobeStore } from "@/stores/wardrobe";
import PhoneFrame from "@/components/PhoneFrame.vue";

const wardrobe = useWardrobeStore();
const router = useRouter();

const file = ref<File | null>(null);
const previewUrl = ref<string | null>(null);

function onFileChange(e: Event) {
  const target = e.target as HTMLInputElement;
  const f = target.files?.[0] ?? null;
  file.value = f;
  if (previewUrl.value) URL.revokeObjectURL(previewUrl.value);
  previewUrl.value = f ? URL.createObjectURL(f) : null;
}

async function onSubmit() {
  if (!file.value) return;
  const created = await wardrobe.createQuick(file.value);
  if (created) {
    router.push({ name: "confirm-clothing", params: { id: created.id } });
  }
}
</script>

<template>
  <PhoneFrame>
    <div class="h-11 flex items-center justify-between px-6 text-[13px] font-medium text-zinc-700">
      <span>9:41</span><span>●●●</span>
    </div>

    <div class="px-5 pt-3 pb-2 flex items-center gap-3">
      <button @click="router.back()" class="text-[15px] text-zinc-500">取消</button>
      <h1 class="text-base font-semibold flex-1 text-center">拍照录入</h1>
      <span class="w-10"></span>
    </div>

    <div class="flex-1 overflow-y-auto px-5">
      <p class="mt-3 text-xs text-zinc-500">
        选一张衣物照片,我们会自动识别类别 / 颜色 / 季节 / 厚度,你确认一下就好。
      </p>

      <label
        class="block mt-3 aspect-[3/4] w-full rounded-2xl overflow-hidden bg-zinc-100 ring-1 ring-zinc-200 cursor-pointer"
      >
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp"
          class="hidden"
          @change="onFileChange"
        />
        <img
          v-if="previewUrl"
          :src="previewUrl"
          class="w-full h-full object-cover"
          alt="预览"
        />
        <div v-else class="w-full h-full flex flex-col items-center justify-center text-zinc-400 text-[15px]">
          <div class="text-3xl">📷</div>
          <div class="mt-2">点击拍照或选择图片</div>
        </div>
      </label>

      <p v-if="wardrobe.error" class="mt-3 text-[15px] text-rose-600">{{ wardrobe.error }}</p>
    </div>

    <div class="px-5 pb-6 pt-3 flex gap-3 border-t border-zinc-100">
      <button
        class="flex-1 py-3 rounded-2xl border border-zinc-300 text-zinc-700 text-[15px]"
        @click="router.back()"
      >
        取消
      </button>
      <button
        :disabled="!file || wardrobe.loading"
        @click="onSubmit"
        class="flex-1 py-3 rounded-2xl bg-zinc-900 text-white text-[15px] font-medium
               disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {{ wardrobe.loading ? "识别中…" : "开始识别" }}
      </button>
    </div>
  </PhoneFrame>
</template>