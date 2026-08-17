<script setup>
import { computed } from "vue";
import { useRouter } from "vue-router";
import ChatRoom from "../components/ChatRoom.vue";

const props = defineProps({
  models: { type: Array, default: () => [] },
  loadingModels: { type: Boolean, default: false },
});

const router = useRouter();
const participants = computed(() =>
  props.models.map((model) => ({
    model: model.id,
    temperature: model.capabilities?.temperature?.default ?? 0.7,
    persona_type: "analyst",
    custom_instruction: null,
  })),
);
</script>

<template>
  <ChatRoom
    :participants="participants"
    :models="models"
    :loading-participants="loadingModels"
    @back="router.push('/')"
  />
</template>
