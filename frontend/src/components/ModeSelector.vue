<script setup>
import { useI18n } from "vue-i18n";
import ModelIcon from "./ModelIcon.vue";

defineProps({
  models: { type: Array, default: () => [] },
  loadingModels: { type: Boolean, default: false },
});
defineEmits(["select-structured", "select-open", "select-simulation"]);
const { t } = useI18n();
</script>

<template>
  <main class="mode-page">
    <section class="mode-shell">
      <header class="mode-header">
        <span class="eyebrow">{{ t("mode.eyebrow") }}</span>
        <h1>{{ t("common.appName") }}</h1>
        <p>{{ t("mode.subtitle") }}</p>
      </header>

      <div class="mode-grid">
        <article class="mode-card featured">
          <span class="card-index">01</span>
          <div>
            <h2>{{ t("mode.structured") }}</h2>
            <p>{{ t("mode.structuredDescription") }}</p>
          </div>
          <div class="action-list">
            <button type="button" @click="$emit('select-structured', 'meeting')">{{ t("mode.meeting") }}</button>
            <button type="button" @click="$emit('select-structured', 'debate')">{{ t("mode.debate") }}</button>
            <button type="button" @click="$emit('select-structured', 'brainstorm')">{{ t("mode.brainstorm") }}</button>
          </div>
        </article>

        <article class="mode-card">
          <span class="card-index">02</span>
          <div>
            <h2>{{ t("mode.openConversation") }}</h2>
            <p>{{ t("mode.openDescription") }}</p>
          </div>
          <button class="single-action" type="button" @click="$emit('select-open')">{{ t("mode.startChat") }}</button>
        </article>

        <article class="mode-card muted">
          <span class="card-index">03</span>
          <div>
            <h2>{{ t("mode.simulation") }}</h2>
            <p>{{ t("mode.simulationDescription") }}</p>
          </div>
          <button class="single-action" type="button" @click="$emit('select-simulation')">{{ t("common.open") }}</button>
        </article>
      </div>

      <section class="model-manager">
        <div><span class="eyebrow">{{ t("mode.modelManager") }}</span><h2>{{ t("mode.availableModels") }}</h2></div>
        <p v-if="loadingModels">{{ t("mode.loadingModels") }}</p>
        <div v-else class="model-manager-list">
          <article v-for="model in models" :key="model.id">
            <div class="model-title">
              <ModelIcon :model="model" :size="24" />
              <strong>{{ model.name }}</strong>
            </div>
            <span>{{ model.provider }}</span>
            <small :class="{ enabled: model.enabled }">{{ model.enabled ? t("common.enabled") : t("common.disabled") }}</small>
          </article>
        </div>
      </section>
    </section>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.mode-page { min-height: 100vh; display: grid; place-items: center; padding: 48px 22px; background: radial-gradient(circle at 15% 0%, #e7efff 0, transparent 38%), #f4f6fa; color: #152033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.mode-shell { width: min(1180px, 100%); }
.mode-header { max-width: 680px; margin-bottom: 38px; }
.eyebrow { color: #2563eb; font-size: 12px; font-weight: 800; letter-spacing: .18em; }
h1 { margin: 12px 0 16px; color: #101828; font-size: clamp(42px, 6vw, 72px); line-height: .98; letter-spacing: -.055em; }
h1 span { color: #3567cf; font-size: .57em; letter-spacing: -.02em; }
.mode-header p { margin: 0; color: #667085; font-size: 18px; line-height: 1.65; }
.mode-grid { display: grid; grid-template-columns: 1.35fr 1fr 1fr; gap: 18px; }
.mode-card { min-height: 390px; display: flex; flex-direction: column; justify-content: space-between; gap: 28px; padding: 26px; border: 1px solid #dce3ed; border-radius: 20px; background: rgb(255 255 255 / 92%); box-shadow: 0 16px 46px rgb(29 48 78 / 7%); }
.mode-card.featured { border-color: #b9caf1; background: linear-gradient(145deg, #fff 45%, #edf3ff); }
.mode-card.muted { background: #f8f9fb; }
.card-index { align-self: flex-end; color: #9ca6b5; font-size: 13px; font-weight: 750; }
h2 { margin: 0 0 14px; color: #172033; font-size: 25px; line-height: 1.2; }
h2 span { color: #526174; font-size: .72em; }
.mode-card p { margin: 0; color: #667085; font-size: 14px; line-height: 1.65; }
.action-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
button { min-height: 58px; padding: 10px 12px; border: 1px solid #cbd5e4; border-radius: 11px; background: #fff; color: #23324b; font: inherit; font-size: 13px; font-weight: 750; line-height: 1.3; cursor: pointer; transition: transform .15s, border-color .15s, box-shadow .15s; }
button span { color: #667085; font-size: 12px; font-weight: 600; }
button:hover:not(:disabled) { transform: translateY(-2px); border-color: #7196e9; box-shadow: 0 8px 20px rgb(37 99 235 / 12%); }
.single-action { width: 100%; background: #1f5bd8; border-color: #1f5bd8; color: #fff; }
.single-action span { color: #dce8ff; }
.model-manager { display: grid; gap: 14px; margin-top: 20px; padding: 22px; border: 1px solid #dce3ed; border-radius: 16px; background: rgb(255 255 255 / 88%); }.model-manager h2 { margin: 6px 0 0; font-size: 20px; }.model-manager-list { display: flex; flex-wrap: wrap; gap: 10px; }.model-manager-list article { min-width: 210px; display: grid; gap: 4px; padding: 12px; border: 1px solid #d8e0ec; border-radius: 10px; background: #fff; }.model-title { display: flex; gap: 8px; align-items: center; }.model-manager-list span { color: #667085; font-size: 12px; }.model-manager-list small { color: #b42318; }.model-manager-list small.enabled { color: #15803d; }
button:disabled { cursor: not-allowed; opacity: .52; background: #e9ecf1; border-color: #dde1e8; color: #7f8997; }
button:disabled span { color: #939ca9; }
@media (max-width: 900px) { .mode-grid { grid-template-columns: 1fr; } .mode-card { min-height: 300px; } }
@media (max-width: 520px) { .mode-page { padding: 28px 12px; } .mode-card { padding: 20px; } .action-list { grid-template-columns: 1fr; } }
</style>
