<script setup lang="ts">
import { onMounted } from "vue";
import { useAuthStore } from "./stores/auth";
import ToastHost from "@/components/ToastHost.vue";

const auth = useAuthStore();

onMounted(async () => {
  // Restore session on app boot: if cookie is present, fetch /me.
  await auth.fetchMe();
});
</script>

<template>
  <RouterView />
  <!-- Global toast host (issue 11.4). Lives outside RouterView so it
       floats over whatever view is mounted. -->
  <ToastHost />
</template>
