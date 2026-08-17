<script setup>
import { useRouter } from "vue-router";
import ModeSelector from "../components/ModeSelector.vue";

defineProps({
  models: { type: Array, default: () => [] },
  loadingModels: { type: Boolean, default: false },
});

const router = useRouter();

function selectStructured(style) {
  router.push({ path: "/discussion", query: { style } });
}
</script>

<template>
  <ModeSelector
    :models="models"
    :loading-models="loadingModels"
    @select-structured="selectStructured"
    @select-open="router.push('/chatroom')"
    @select-simulation="router.push('/simulation')"
  />
</template>
