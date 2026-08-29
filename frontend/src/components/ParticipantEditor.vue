<script setup>
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { assignModerator, ensureModeratorLast, insertBeforeModerator } from "../utils/participantOrder.js";
import { filterModels } from "../utils/modelSearch.js";
import ModelIcon from "./ModelIcon.vue";

const PERSONA_OPTIONS = [
  { value: "analyst", key: "participant.analyst" },
  { value: "debater", key: "participant.debater" },
  { value: "creative", key: "participant.creativePersona" },
  { value: "teacher", key: "participant.teacher" },
  { value: "researcher", key: "participant.researcher" },
  { value: "strategist", key: "participant.strategist" },
  { value: "moderator", key: "participant.moderator" },
];

const participants = defineModel("participants", { required: true });
const props = defineProps({
  models: { type: Array, required: true },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
});
const { t } = useI18n();

const draggedModelId = ref("");
const dragOverIndex = ref(null);
const suppressClickAssign = ref(false);
const modelSearch = ref("");
const assignedModelIds = computed(
  () => new Set(participants.value.map((participant) => participant.modelId).filter(Boolean)),
);
const filteredModels = computed(() => filterModels(props.models, modelSearch.value));

watch(
  participants,
  (value) => ensureModeratorLast(value),
  { deep: true, immediate: true },
);

function modelById(modelId) {
  return props.models.find((model) => model.id === modelId);
}

function temperatureCapability(participant) {
  return modelById(participant.modelId)?.capabilities?.temperature || {
    mode: "variable", default: 0.7, min: 0.0, max: 1.5,
  };
}

function isTemperatureFixed(participant) {
  return temperatureCapability(participant).mode === "fixed";
}

function actualTemperature(participant) {
  const capability = temperatureCapability(participant);
  return capability.mode === "fixed" ? capability.value : participant.temperature;
}

function newParticipant(model = null) {
  return {
    modelId: model?.id || null,
    temperature: model?.capabilities?.temperature?.default ?? 0.7,
    personaType: "analyst",
    customInstruction: "",
  };
}

function startDragging(modelId) {
  if (props.disabled) return;
  draggedModelId.value = modelId;
  suppressClickAssign.value = true;
}

function stopDragging() {
  draggedModelId.value = "";
  dragOverIndex.value = null;
  window.setTimeout(() => {
    suppressClickAssign.value = false;
  }, 0);
}

function dropModel(index) {
  const modelId = draggedModelId.value;
  if (!modelId || props.disabled) return;

  const target = participants.value[index];
  target.modelId = modelId;
  const model = modelById(modelId);
  if (model) target.temperature = model.capabilities?.temperature?.default ?? target.temperature;
  stopDragging();
}

function assignModelToFirstAvailableSeat(modelId) {
  if (!modelId || props.disabled || suppressClickAssign.value) return;
  const target = participants.value.find((participant) => !participant.modelId);
  if (!target) return;
  target.modelId = modelId;
  const model = modelById(modelId);
  if (model) target.temperature = model.capabilities?.temperature?.default ?? target.temperature;
}

function adjustTemperature(participant, event) {
  if (isTemperatureFixed(participant)) return;
  const capability = temperatureCapability(participant);
  const direction = event.deltaY < 0 ? 0.1 : -0.1;
  participant.temperature = Math.min(
    capability.max ?? 1.5,
    Math.max(capability.min ?? 0, Math.round((participant.temperature + direction) * 10) / 10),
  );
}

function addParticipant() {
  insertBeforeModerator(participants.value, newParticipant());
}

function setPersonaType(index, personaType) {
  if (props.disabled) return;
  const participant = participants.value[index];
  if (personaType === "moderator") {
    assignModerator(participants.value, index);
  } else {
    participant.personaType = personaType;
  }
}

function removeParticipant(index) {
  if (props.disabled || participants.value.length <= 1) return;
  participants.value.splice(index, 1);
  ensureModeratorLast(participants.value);
}

function removeModel(index) {
  if (!props.disabled) participants.value[index].modelId = null;
}

function clearModelSearch() {
  modelSearch.value = "";
}
</script>

<template>
  <section class="participant-field">
    <div class="section-heading">
      <div>
        <h2>{{ t("participant.participants") }}</h2>
        <p>{{ t("participant.description") }}</p>
      </div>
      <button type="button" class="secondary-button" :disabled="disabled" @click="addParticipant">{{ t("participant.addSeat") }}</button>
    </div>

    <p v-if="loading" class="notice">{{ t("participant.loadingModels") }}</p>

    <div v-else class="participant-editor">
      <div class="participant-table">
        <div class="participant-header">
          <span>{{ t("participant.speakingOrder") }}</span>
          <span>{{ t("participant.personaSettings") }}</span>
          <span>{{ t("participant.aiModel") }}</span>
        </div>

        <article v-for="(participant, index) in participants" :key="index" class="participant-row" :class="{ 'moderator-row': participant.personaType === 'moderator' }">
          <div class="order-cell">
            <span class="order-number">{{ index + 1 }}</span>
            <span>{{ t("participant.speakerNumber", { number: index + 1 }) }}</span>
          </div>

          <div class="persona-card">
            <h3>{{ modelById(participant.modelId)?.name || t("participant.unassigned") }}</h3>
            <label class="persona-field">
              <span>{{ t("participant.persona") }}</span>
              <select :value="participant.personaType || 'analyst'" :disabled="disabled || participant.personaType === 'moderator'" @change="setPersonaType(index, $event.target.value)">
                <option v-for="option in PERSONA_OPTIONS" :key="option.value" :value="option.value">{{ t(option.key) }}</option>
              </select>
            </label>
            <details class="advanced-settings">
              <summary>{{ t("participant.advancedSettings") }} <span class="accordion-arrow">▼</span></summary>
              <label class="temperature-field">
                <span>{{ t("participant.temperature") }}</span>
                <span v-if="isTemperatureFixed(participant)" class="temperature-values fixed-temperature-value">
                  <small>{{ t("participant.temperature") }}: <strong>{{ Number(actualTemperature(participant)).toFixed(1) }}</strong> 🔒</small>
                </span>
                <span v-else class="temperature-values">
                  <small>{{ t("participant.requestedTemperature") }}: <strong>{{ Number(participant.temperature).toFixed(1) }}</strong></small>
                  <small>{{ t("participant.actualTemperature") }}: <strong>{{ Number(actualTemperature(participant)).toFixed(1) }}</strong></small>
                </span>
                <template v-if="isTemperatureFixed(participant)">
                  <input :value="actualTemperature(participant)" type="range" min="0" max="1.5" step="0.1" disabled />
                  <span class="fixed-badge">{{ t("participant.fixedByModel") }}</span>
                </template>
                <template v-else>
                  <input v-model.number="participant.temperature" type="range" :min="temperatureCapability(participant).min" :max="temperatureCapability(participant).max" step="0.1" :disabled="disabled" @wheel.prevent="adjustTemperature(participant, $event)" />
                  <span class="range-labels"><small>{{ Number(temperatureCapability(participant).min ?? 0).toFixed(1) }}<br />{{ t("participant.precise") }}</small><small>{{ Number(temperatureCapability(participant).default ?? 0.7).toFixed(1) }}<br />{{ t("participant.balanced") }}</small><small>{{ Number(temperatureCapability(participant).max ?? 1.5).toFixed(1) }}<br />{{ t("participant.creative") }}</small></span>
                </template>
              </label>
              <label class="prompt-field">
                <span>{{ t("participant.systemPrompt") }}</span>
                <small>{{ t("participant.customInstructionHelp") }}</small>
                <textarea v-model="participant.customInstruction" maxlength="500" :disabled="disabled" :placeholder="t('participant.customInstructionPlaceholder')" />
              </label>
            </details>
          </div>

          <div class="model-dropzone" :class="{ 'is-over': dragOverIndex === index, 'has-model': participant.modelId }" @dragenter.prevent="dragOverIndex = index" @dragover.prevent="dragOverIndex = index" @dragleave="dragOverIndex = null" @drop.prevent="dropModel(index)">
            <div v-if="participant.modelId" class="assigned-model">
              <ModelIcon :model="modelById(participant.modelId)" :model-id="participant.modelId" :size="34" />
              <span><strong>{{ modelById(participant.modelId)?.name }}</strong><small>{{ t("common.model") }}: {{ participant.modelId }}</small></span>
              <button type="button" :aria-label="t('participant.removeModel')" :disabled="disabled" @click="removeModel(index)">×</button>
            </div>
            <span v-else class="drop-hint">{{ t("participant.dropModel") }}</span>
          </div>

          <button type="button" class="remove-row" :aria-label="t('participant.deleteSeat')" :disabled="disabled || participants.length === 1 || participant.personaType === 'moderator'" @click="removeParticipant(index)">×</button>
        </article>
      </div>

      <aside class="model-library">
        <div class="library-heading">
          <strong>{{ t("participant.modelLibrary") }}</strong>
          <small>{{ t("participant.dragHint") }}</small>
          <label class="model-search">
            <span class="search-icon">⌕</span>
            <input
              v-model="modelSearch"
              type="search"
              :placeholder="t('participant.searchModels')"
              autocomplete="off"
            />
            <button
              v-if="modelSearch"
              type="button"
              :aria-label="t('participant.clearSearch')"
              @click="clearModelSearch"
            >
              ×
            </button>
          </label>
        </div>
        <p v-if="!filteredModels.length" class="no-models">{{ t("participant.noModels") }}</p>
        <div v-for="model in filteredModels" :key="model.id" class="draggable-model" :class="{ 'is-assigned': assignedModelIds.has(model.id) }" :draggable="!disabled" @click="assignModelToFirstAvailableSeat(model.id)" @dragstart="startDragging(model.id)" @dragend="stopDragging">
          <span class="drag-handle">⋮⋮</span><ModelIcon :model="model" :size="32" /><span><strong>{{ model.name }} <em v-if="model.is_custom">{{ t("common.custom") }}</em></strong><small>{{ model.description }}</small></span>
        </div>
      </aside>
    </div>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.participant-field { --app-header-height: 58px; --library-top-spacing: 16px; max-width: 100%; margin-top: 28px; }
.section-heading { display: flex; justify-content: space-between; gap: 20px; align-items: flex-end; margin-bottom: 14px; }
h2 { margin: 0 0 4px; color: #172033; font-size: 18px; line-height: 1.35; }
h2 span { color: #667085; font-size: .88em; }
.section-heading p { margin: 0; color: #667085; line-height: 1.6; }
.secondary-button { padding: 9px 14px; border: 1px solid #c6d0df; border-radius: 9px; background: #fff; color: #1d4ed8; font: inherit; font-weight: 700; cursor: pointer; line-height: 1.25; }
.participant-editor { display: grid; grid-template-columns: minmax(0, 1fr) minmax(220px, 280px); gap: 16px; align-items: start; max-width: 100%; }
.participant-table, .model-library { min-width: 0; border: 1px solid #dce1e8; border-radius: 12px; overflow: hidden; }
.participant-header, .participant-row { display: grid; grid-template-columns: 86px minmax(260px, 1fr) minmax(220px, 320px); gap: 12px; align-items: center; min-width: 0; }
.participant-header { padding: 10px 38px 10px 12px; background: #f7f8fa; color: #667085; font-size: 12px; font-weight: 750; line-height: 1.35; }
.participant-row { position: relative; min-height: 150px; padding: 12px 38px 12px 12px; border-top: 1px solid #e8ebef; }
.order-cell, .assigned-model, .draggable-model { display: flex; gap: 10px; align-items: center; }
.order-cell { color: #475467; font-size: 12px; line-height: 1.35; }
.order-number { display: grid; flex: 0 0 auto; place-items: center; width: 34px; height: 34px; border-radius: 9px; background: #eaf0ff; color: #1d4ed8; font-weight: 800; }
.persona-card { min-width: 0; display: grid; gap: 10px; padding: 12px; border: 1px solid #dce3ee; border-radius: 11px; background: #fbfcfe; }
.persona-card h3 { margin: 0; color: #172033; font-size: 16px; }
.moderator-row { background: #f8f5ff; }.moderator-row .persona-card { border-color: #b9a7e8; background: #fcfaff; }
.temperature-field, .prompt-field, .persona-field { display: grid; gap: 7px; color: #475467; font-size: 13px; font-weight: 650; }
.persona-field select { width: 100%; min-width: 0; padding: 8px 10px; border: 1px solid #bbc4d0; border-radius: 8px; background: #fff; color: #172033; font: inherit; }
.advanced-settings { padding-top: 0; color: #667085; font-size: 13px; }.advanced-settings summary { display: flex; justify-content: space-between; cursor: pointer; font-weight: 700; list-style: none; }.advanced-settings summary::-webkit-details-marker { display: none; }.accordion-arrow { transition: transform .15s ease; }.advanced-settings[open] .accordion-arrow { transform: rotate(180deg); }.advanced-settings[open] { display: grid; gap: 14px; padding: 10px; border: 1px solid #dce3ee; border-radius: 9px; background: #fff; }.advanced-settings .prompt-field small { color: #667085; font-weight: 400; line-height: 1.45; }
.temperature-field input { width: 100%; accent-color: #2563eb; }
.temperature-values { display: flex; flex-wrap: wrap; gap: 8px 18px; color: #667085; font-weight: 500; }
.temperature-values strong { color: #172033; }
.fixed-temperature-value strong { color: #1d4ed8; }
.fixed-badge { justify-self: start; padding: 5px 8px; border-radius: 999px; background: #eef2f6; color: #475467; font-size: 12px; font-weight: 700; }
.range-labels { display: flex; justify-content: space-between; color: #7b8492; font-weight: 500; line-height: 1.35; }
.range-labels small:nth-child(2) { text-align: center; }.range-labels small:last-child { text-align: right; }
.prompt-field textarea { width: 100%; min-height: 82px; padding: 10px; border: 1px solid #bbc4d0; border-radius: 8px; color: #172033; font: inherit; resize: vertical; }.persona-field select:focus, .prompt-field textarea:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
.model-dropzone { min-width: 0; min-height: 72px; display: flex; align-items: center; padding: 9px; border: 1.5px dashed #bdc6d3; border-radius: 10px; background: #fafbfc; transition: .15s ease; }
.model-dropzone.is-over { border-color: #2563eb; background: #eff6ff; box-shadow: 0 0 0 3px rgb(37 99 235 / 10%); }.model-dropzone.has-model { border-style: solid; border-color: #c8d5ed; background: #f7f9ff; }
.drop-hint { width: 100%; color: #8a94a3; font-size: 13px; text-align: center; line-height: 1.5; }.assigned-model { width: 100%; }
.assigned-model > span:nth-child(2), .draggable-model > span:last-child { min-width: 0; display: grid; gap: 3px; }.assigned-model small, .draggable-model small { color: #667085; font-size: 12px; line-height: 1.4; white-space: pre-line; }
.assigned-model button, .remove-row { border: 0; background: transparent; color: #8f99a8; font-size: 22px; cursor: pointer; }.assigned-model button { margin-left: auto; }.remove-row { position: absolute; right: 11px; }
.model-library { position: sticky; top: calc(var(--app-header-height) + var(--library-top-spacing)); align-self: flex-start; max-height: calc(100vh - var(--app-header-height) - var(--library-top-spacing) - 18px); padding: 10px; overflow-y: auto; overflow-x: hidden; background: #f8f9fb; overscroll-behavior: contain; }.library-heading { position: sticky; top: -10px; z-index: 2; display: grid; gap: 8px; margin: -10px -10px 8px; padding: 10px 10px 9px; border-bottom: 1px solid #e5e9f0; background: #f8f9fb; color: #172033; line-height: 1.35; }.library-heading small { color: #667085; font-size: 11px; line-height: 1.35; }
.model-search { position: relative; display: flex; align-items: center; gap: 6px; min-width: 0; color: #667085; }.model-search input { width: 100%; min-width: 0; padding: 8px 28px 8px 28px; border: 1px solid #c7d0de; border-radius: 9px; background: #fff; color: #172033; font: inherit; font-size: 13px; }.model-search input:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }.search-icon { position: absolute; left: 10px; color: #8a94a3; font-weight: 800; pointer-events: none; }.model-search button { position: absolute; right: 7px; display: grid; place-items: center; width: 20px; height: 20px; padding: 0; border: 0; border-radius: 999px; background: #eef2f6; color: #667085; cursor: pointer; font-weight: 800; }
.draggable-model { min-width: 0; margin-top: 7px; padding: 8px 8px; border: 1px solid #d8dee8; border-radius: 9px; background: #fff; cursor: grab; user-select: none; line-height: 1.25; }.draggable-model.is-assigned { border-color: #a9bfea; background: #f1f5ff; }.draggable-model em { display: inline-block; margin-left: 4px; padding: 2px 5px; border-radius: 999px; background: #eef2ff; color: #4338ca; font-size: 10px; font-style: normal; }.drag-handle { color: #a2aab7; letter-spacing: -3px; }.no-models { margin: 10px 0 0; padding: 14px 10px; border: 1px dashed #cbd5e1; border-radius: 9px; background: #fff; color: #667085; text-align: center; line-height: 1.45; }
button:disabled { cursor: not-allowed; opacity: .5; }.notice { color: #667085; }
@media (max-width: 950px) { .participant-editor { grid-template-columns: minmax(0, 1fr); }.model-library { position: static; grid-row: 1; display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; max-height: 360px; }.library-heading { position: sticky; grid-column: 1 / -1; margin: -10px -10px 0; }.draggable-model { margin-top: 0; }.no-models { grid-column: 1 / -1; }.participant-header { display: none; }.participant-row { grid-template-columns: minmax(0, 1fr); min-height: 0; padding: 14px 40px 14px 14px; } }
@media (max-width: 650px) { .section-heading { align-items: flex-start; flex-direction: column; } }
</style>
