<script setup>
import { computed, ref, watch } from "vue";
import { modelIcon, modelInitial } from "../utils/modelIcons.js";

const props = defineProps({
  model: { type: Object, default: null },
  modelId: { type: String, default: "" },
  name: { type: String, default: "" },
  size: { type: Number, default: 32 },
});

const failed = ref(false);
const identity = computed(() => props.model?.id || props.modelId || props.name);
const icon = computed(() => modelIcon(identity.value));
const label = computed(() => props.model?.name || props.name || props.modelId || "AI");
const initial = computed(() => modelInitial(props.model || props.name || props.modelId));
const emoji = computed(() => (
  props.model?.icon_type === "emoji" && props.model?.icon_value
    ? props.model.icon_value
    : ""
));

watch(icon, () => {
  failed.value = false;
});
</script>

<template>
  <span
    class="model-icon"
    :style="{ width: `${size}px`, height: `${size}px` }"
    aria-hidden="true"
  >
    <span v-if="emoji" class="emoji">{{ emoji }}</span>
    <img
      v-else-if="icon && !failed"
      :src="icon"
      :alt="`${label} icon`"
      @error="failed = true"
    />
    <span v-else class="fallback">{{ initial }}</span>
  </span>
</template>

<style scoped>
.model-icon {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  overflow: hidden;
  border-radius: 999px;
  background: #eef4ff;
  color: #1d4ed8;
  font-weight: 850;
}

.model-icon img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.fallback {
  line-height: 1;
}

.emoji {
  font-size: .85em;
  line-height: 1;
}
</style>
