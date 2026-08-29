<script setup>
import { useI18n } from "vue-i18n";

const rounds = defineModel("rounds", { required: true });
const discussionStyle = defineModel("discussionStyle", { required: true });
const responseStyle = defineModel("responseStyle", { required: true });

defineProps({
  disabled: { type: Boolean, default: false },
});
const { t } = useI18n();
</script>

<template>
  <div class="settings-grid">
    <div class="field mode-field">
      <label for="rounds">{{ t("settings.rounds") }}</label>
      <input id="rounds" v-model.number="rounds" type="number" min="1" max="10" :disabled="disabled" />
    </div>

    <div class="field response-style-field">
      <label>{{ t("settings.responseStyle") }}</label>
      <div class="response-style-list">
        <label><input v-model="responseStyle" type="radio" value="short" :disabled="disabled" /><span><strong>{{ t("settings.short") }}</strong><small>{{ t("settings.shortDescription") }}</small></span></label>
        <label><input v-model="responseStyle" type="radio" value="normal" :disabled="disabled" /><span><strong>{{ t("settings.normal") }}</strong><small>{{ t("settings.normalDescription") }}</small></span></label>
        <label><input v-model="responseStyle" type="radio" value="detailed" :disabled="disabled" /><span><strong>{{ t("settings.detailed") }}</strong><small>{{ t("settings.detailedDescription") }}</small></span></label>
        <label><input v-model="responseStyle" type="radio" value="unlimited" :disabled="disabled" /><span><strong>{{ t("settings.unlimited") }}</strong><small>{{ t("settings.unlimitedDescription") }}</small></span></label>
      </div>
    </div>

    <div class="field">
      <label>{{ t("settings.discussionMode") }}</label>
      <div class="style-list">
        <label class="style-option">
          <input v-model="discussionStyle" type="radio" value="meeting" :disabled="disabled" />
          <span><strong>{{ t("settings.meeting") }}</strong><small>{{ t("settings.meetingDescription") }}</small></span>
        </label>
        <label class="style-option">
          <input v-model="discussionStyle" type="radio" value="debate" :disabled="disabled" />
          <span><strong>{{ t("settings.debate") }}</strong><small>{{ t("settings.debateDescription") }}</small></span>
        </label>
        <label class="style-option">
          <input v-model="discussionStyle" type="radio" value="brainstorm" :disabled="disabled" />
          <span><strong>{{ t("settings.brainstorm") }}</strong><small>{{ t("settings.brainstormDescription") }}</small></span>
        </label>
      </div>
    </div>
  </div>
</template>

<style scoped>
* { box-sizing: border-box; }
.settings-grid { display: grid; grid-template-columns: 140px 1fr; gap: 24px; }
.field { margin-bottom: 24px; }
.field > label { display: block; margin-bottom: 9px; color: #172033; font-weight: 750; line-height: 1.35; }
.field > label span { color: #667085; font-size: .88em; }
input[type="number"] { width: 110px; padding: 10px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; }
input:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
.mode-field { grid-column: 1 / -1; }
.style-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
.style-option { display: flex; gap: 10px; padding: 13px; border: 1px solid #dce1e8; border-radius: 10px; cursor: pointer; }
.style-option:has(input:checked) { border-color: #7ea3f5; background: #f4f7ff; }
.style-option span { display: grid; gap: 5px; color: #172033; line-height: 1.35; }
.style-option small { color: #667085; }
.response-style-field { grid-column: 1 / -1; }.response-style-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; }.response-style-list label { display: flex; gap: 8px; align-items: flex-start; min-width: 0; padding: 12px; border: 1px solid #dce1e8; border-radius: 9px; cursor: pointer; }.response-style-list label:has(input:checked) { border-color: #7ea3f5; background: #f4f7ff; }.response-style-list span { display: grid; gap: 5px; min-width: 0; line-height: 1.4; overflow-wrap: anywhere; }.response-style-list small { color: #667085; }
@media (min-width: 1060px) { .response-style-list { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
@media (max-width: 650px) { .settings-grid, .style-list, .response-style-list { grid-template-columns: 1fr; } }
</style>
