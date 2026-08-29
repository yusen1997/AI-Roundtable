<script setup>
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { apiFetch, apiRequest } from "../utils/api.js";
import SimulationSeatManager from "./SimulationSeatManager.vue";
import WerewolfGameRoom from "./WerewolfGameRoom.vue";
import WerewolfTimeline from "./WerewolfTimeline.vue";

const props = defineProps({
  models: { type: Array, default: () => [] },
});

const { t } = useI18n();

const playerCount = ref(9);
const hasBadge = ref(false);
const hasGuard = ref(false);
const hasWitch = ref(true);
const hasHunter = ref(true);
const seats = ref([]);
const simulationId = ref("");
const state = ref(null);
const godView = ref(null);
const events = ref([]);
const conversation = ref([]);
const isLoading = ref(false);
const isLive = ref(false);
const liveStatus = ref("idle");
const errorMessage = ref("");
const actionSeat = ref(1);
const actionType = ref("kill");
const actionTarget = ref(2);
const speechSeat = ref(1);
const speechContent = ref("");
let streamAbortController = null;

const ROLE_OPTIONS = [
  { id: "hidden", labelKey: "werewolf.hidden" },
  { id: "werewolf", labelKey: "werewolf.werewolf" },
  { id: "seer", labelKey: "werewolf.seer" },
  { id: "witch", labelKey: "werewolf.witch" },
  { id: "guard", labelKey: "werewolf.guard" },
  { id: "hunter", labelKey: "werewolf.hunter" },
  { id: "villager", labelKey: "werewolf.villager" },
];

const translatedRoleOptions = computed(() => ROLE_OPTIONS.map((role) => ({
  ...role,
  label: t(role.labelKey),
})));
const roleLabelMap = computed(() => Object.fromEntries(
  ROLE_OPTIONS.map((role) => [role.id, t(role.labelKey)]),
));

const roleCounts = computed(() => {
  const wolves = Math.max(1, Math.floor(Number(playerCount.value) / 3));
  const seer = Number(playerCount.value) >= 6 ? 1 : 0;
  const witch = hasWitch.value && Number(playerCount.value) >= 6 ? 1 : 0;
  const hunter = hasHunter.value && Number(playerCount.value) >= 8 ? 1 : 0;
  const guard = hasGuard.value ? 1 : 0;
  const villager = Number(playerCount.value) - wolves - seer - witch - guard - hunter;
  return {
    werewolf: wolves,
    seer,
    witch,
    guard,
    hunter,
    villager: Math.max(0, villager),
  };
});

watch(playerCount, (count) => {
  actionTarget.value = Math.min(Number(count), Math.max(1, actionTarget.value));
});

function modelById(modelId) {
  return props.models.find((model) => model.id === modelId);
}

function playerPayload() {
  return seats.value.map((seat) => {
    const model = modelById(seat.modelId);
    return {
      model: seat.modelId,
      ai_model: seat.modelId,
      provider: model?.provider || seat.modelId || "",
      persona: seat.personaId || "analyst",
      role: seat.roleId || "hidden",
    };
  });
}

async function createGame() {
  errorMessage.value = "";
  isLoading.value = true;
  try {
    const payload = await apiRequest("/api/werewolf/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        player_count: Number(playerCount.value),
        config: {
          roles: roleCounts.value,
          has_badge: hasBadge.value,
          has_guard: hasGuard.value,
          has_witch: hasWitch.value,
          has_hunter: hasHunter.value,
          tie_mode: "random",
        },
        players: playerPayload(),
      }),
    });
    simulationId.value = payload.simulation_id;
    state.value = {
      phase: payload.phase,
      status: payload.status,
      alive_players: payload.seats.map((seat) => seat.seat_number),
      dead_players: [],
    };
    events.value = payload.event_log || [];
    godView.value = null;
    conversation.value = [];
    liveStatus.value = "idle";
    stopLiveStream();
    await refreshState();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("werewolf.failedCreateGame");
  } finally {
    isLoading.value = false;
  }
}

async function startAiGame() {
  if (!simulationId.value) return;
  errorMessage.value = "";
  startLiveStream();
  const payload = await apiRequest(`/api/werewolf/${simulationId.value}/ai-game/start`, {
    method: "POST",
  });
  liveStatus.value = payload.status || "running";
}

async function pauseAiGame() {
  if (!simulationId.value) return;
  const payload = await apiRequest(`/api/werewolf/${simulationId.value}/ai-game/pause`, {
    method: "POST",
  });
  liveStatus.value = payload.status || "paused";
}

async function resumeAiGame() {
  if (!simulationId.value) return;
  startLiveStream();
  const payload = await apiRequest(`/api/werewolf/${simulationId.value}/ai-game/resume`, {
    method: "POST",
  });
  liveStatus.value = payload.status || "running";
}

async function stopAiGame() {
  if (!simulationId.value) return;
  const payload = await apiRequest(`/api/werewolf/${simulationId.value}/ai-game/stop`, {
    method: "POST",
  });
  liveStatus.value = payload.status || "stopping";
}

async function startLiveStream() {
  if (!simulationId.value || isLive.value) return;
  isLive.value = true;
  streamAbortController = new AbortController();
  const fromIndex = events.value.length;
  try {
    const response = await apiFetch(
      `/api/werewolf/${simulationId.value}/events/stream?from_index=${fromIndex}&follow=true&timeout_seconds=120`,
      { signal: streamAbortController.signal },
    );
    if (!response.ok || !response.body) throw new Error(t("werewolf.liveStreamFailed"));
    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() || "";
      for (const frame of frames) handleSseFrame(frame);
    }
    if (buffer.trim()) handleSseFrame(buffer);
  } catch (error) {
    if (error.name !== "AbortError") {
      errorMessage.value = error instanceof Error ? error.message : t("werewolf.liveStreamFailed");
    }
  } finally {
    isLive.value = false;
    streamAbortController = null;
  }
}

function stopLiveStream() {
  if (streamAbortController) streamAbortController.abort();
  streamAbortController = null;
  isLive.value = false;
}

function handleSseFrame(frame) {
  const data = frame
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart())
    .join("\n")
    .trim();
  if (!data) return;
  appendLiveEvent(JSON.parse(data));
}

function appendLiveEvent(event) {
  if (!event || event.event_type === "REPLAY_COMPLETE") {
    if (event?.event_type === "REPLAY_COMPLETE") isLive.value = false;
    return;
  }
  const eventKey = `${event.index ?? ""}-${event.event_type}-${event.timestamp}`;
  const exists = events.value.some((item, index) =>
    `${item.index ?? index}-${item.event_type}-${item.timestamp}` === eventKey
  );
  if (!exists) events.value = [...events.value, event];
  if (event.event_type === "AI_THINKING") {
    liveStatus.value = `Seat ${event.payload?.seat_number} ${event.payload?.phase}...`;
  } else if (event.event_type === "GAME_RESULT") {
    liveStatus.value = "completed";
    refreshState();
  }
}

async function refreshState() {
  if (!simulationId.value) return;
  state.value = await apiRequest(`/api/werewolf/${simulationId.value}/state`);
  await loadEvents();
}

async function loadGodView() {
  if (!simulationId.value) return;
  godView.value = await apiRequest(`/api/werewolf/${simulationId.value}/god-view`);
  events.value = godView.value.history || events.value;
  conversation.value = godView.value.conversation || conversation.value;
}

async function loadConversation() {
  if (!simulationId.value) return;
  conversation.value = await apiRequest(`/api/werewolf/${simulationId.value}/conversation`);
}

async function startGodMode() {
  if (!simulationId.value) return;
  await apiRequest(`/api/werewolf/${simulationId.value}/god/start`, { method: "POST" });
  await refreshState();
  await loadConversation();
  await loadEvents();
}

async function advanceGodMode() {
  if (!simulationId.value) return;
  const payload = await apiRequest(`/api/werewolf/${simulationId.value}/god/advance`, { method: "POST" });
  events.value = [...events.value, ...(payload.events || [])];
  await refreshState();
  await loadConversation();
}

async function startHostedVote() {
  if (!simulationId.value) return;
  await apiRequest(`/api/werewolf/${simulationId.value}/vote/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ start_seat: 1, direction: "clockwise" }),
  });
  await loadConversation();
  await loadEvents();
}

async function generateSpeech() {
  if (!simulationId.value) return;
  liveStatus.value = t("werewolf.generatingSpeech");
  await apiRequest(`/api/werewolf/${simulationId.value}/speaker/next`, {
    method: "POST",
  });
  await refreshState();
  await loadConversation();
  await loadEvents();
}

async function generateVote() {
  if (!simulationId.value) return;
  liveStatus.value = t("werewolf.generatingVotes");
  await apiRequest(`/api/werewolf/${simulationId.value}/ai-vote/start`, {
    method: "POST",
  });
  await refreshState();
  await loadEvents();
}

async function generateNightAction() {
  if (!simulationId.value) return;
  liveStatus.value = t("werewolf.generatingNightActions");
  await apiRequest(`/api/werewolf/${simulationId.value}/night-action/start`, {
    method: "POST",
  });
  await refreshState();
  await loadGodView();
  await loadEvents();
}

async function loadEvents() {
  if (!simulationId.value) return;
  events.value = await apiRequest(`/api/werewolf/${simulationId.value}/events`);
}

async function advancePhase() {
  if (!simulationId.value) return;
  const payload = await apiRequest(`/api/werewolf/${simulationId.value}/advance`, {
    method: "POST",
  });
  events.value = [...events.value, ...(payload.events || [])];
  await refreshState();
}

async function submitAction() {
  if (!simulationId.value) return;
  await apiRequest(`/api/werewolf/${simulationId.value}/action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      seat: Number(actionSeat.value),
      action: {
        type: actionType.value,
        target: Number(actionTarget.value),
      },
    }),
  });
  await loadEvents();
}

async function recordSpeech() {
  if (!simulationId.value || !speechContent.value.trim()) return;
  const event = await apiRequest(`/api/werewolf/${simulationId.value}/speech`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      seat: Number(speechSeat.value),
      content: speechContent.value.trim(),
    }),
  });
  events.value = [...events.value, event];
  speechContent.value = "";
}
</script>

<template>
  <section class="werewolf-console">
    <header class="console-header">
      <div>
        <span class="eyebrow">WEREWOLF V1</span>
        <h2>{{ t("werewolf.godConsole") }}</h2>
        <p>{{ t("werewolf.godConsoleSubtitle") }}</p>
      </div>
      <div v-if="simulationId" class="simulation-id">
        {{ t("simulation.simulationId") }}<br /><strong>{{ simulationId }}</strong>
      </div>
    </header>

    <div class="setup-grid">
      <label>
        {{ t("werewolf.playerCount") }}
        <input v-model.number="playerCount" type="number" min="3" max="12" />
      </label>
      <label class="check"><input v-model="hasBadge" type="checkbox" /> {{ t("werewolf.sheriffBadge") }}</label>
      <label class="check"><input v-model="hasGuard" type="checkbox" /> {{ t("werewolf.guard") }}</label>
      <label class="check"><input v-model="hasWitch" type="checkbox" /> {{ t("werewolf.witch") }}</label>
      <label class="check"><input v-model="hasHunter" type="checkbox" /> {{ t("werewolf.hunter") }}</label>
    </div>

    <div class="roles-preview">
      <span v-for="(count, role) in roleCounts" :key="role">
        {{ roleLabelMap[role] || role }}: <strong>{{ count }}</strong>
      </span>
    </div>

    <SimulationSeatManager
      v-model="seats"
      :models="models"
      :initial-count="playerCount"
      :min-seats="3"
      :roles="translatedRoleOptions"
      show-roles
    />

    <div class="actions">
      <button type="button" :disabled="isLoading" @click="createGame">
        {{ simulationId ? t("werewolf.createNewGame") : t("werewolf.createGame") }}
      </button>
      <button type="button" :disabled="!simulationId" @click="refreshState">{{ t("werewolf.refreshState") }}</button>
      <button type="button" :disabled="!simulationId" @click="loadGodView">{{ t("werewolf.godView") }}</button>
      <button type="button" :disabled="!simulationId" @click="advancePhase">{{ t("werewolf.advancePhase") }}</button>
    </div>

    <section v-if="simulationId" class="live-panel">
      <div>
        <h3>{{ t("werewolf.aiMatchMode") }}</h3>
        <p>{{ t("werewolf.liveStatus") }}: <strong>{{ liveStatus }}</strong></p>
      </div>
      <div class="actions">
        <button type="button" @click="startAiGame">{{ t("werewolf.startAiGame") }}</button>
        <button type="button" @click="pauseAiGame">{{ t("werewolf.pause") }}</button>
        <button type="button" @click="resumeAiGame">{{ t("werewolf.resume") }}</button>
        <button type="button" @click="stopAiGame">{{ t("werewolf.stop") }}</button>
        <button type="button" @click="startLiveStream">
          {{ isLive ? t("werewolf.liveModeOn") : t("werewolf.liveMode") }}
        </button>
      </div>
    </section>

    <p v-if="errorMessage" class="error">{{ errorMessage }}</p>

    <section v-if="state" class="state-card">
      <h3>{{ t("werewolf.publicState") }}</h3>
      <div class="state-grid">
        <span>{{ t("werewolf.phase") }}: <strong>{{ state.phase }}</strong></span>
        <span>{{ t("werewolf.day") }}: <strong>{{ state.day }}</strong></span>
        <span>{{ t("werewolf.alive") }}: <strong>{{ state.alive_players?.join(", ") }}</strong></span>
        <span>{{ t("werewolf.dead") }}: <strong>{{ state.dead_players?.join(", ") || "-" }}</strong></span>
        <span>{{ t("werewolf.winner") }}: <strong>{{ state.winner || "-" }}</strong></span>
      </div>
    </section>

    <section v-if="simulationId" class="manual-panel">
      <h3>{{ t("werewolf.manualAction") }}</h3>
      <div class="manual-grid">
        <label>{{ t("werewolf.seat") }}<input v-model.number="actionSeat" type="number" min="1" :max="playerCount" /></label>
        <label>
          {{ t("werewolf.action") }}
          <select v-model="actionType">
            <option value="kill">kill</option>
            <option value="inspect">inspect</option>
            <option value="save">save</option>
            <option value="poison">poison</option>
            <option value="protect">protect</option>
            <option value="vote">vote</option>
            <option value="shoot">shoot</option>
            <option value="skip">skip</option>
          </select>
        </label>
        <label>{{ t("werewolf.target") }}<input v-model.number="actionTarget" type="number" min="1" :max="playerCount" /></label>
        <button type="button" @click="submitAction">{{ t("common.submit") }}</button>
      </div>
    </section>

    <section v-if="simulationId" class="manual-panel">
      <h3>{{ t("werewolf.daySpeechEvent") }}</h3>
      <div class="speech-grid">
        <label>{{ t("werewolf.seat") }}<input v-model.number="speechSeat" type="number" min="1" :max="playerCount" /></label>
        <textarea v-model="speechContent" :placeholder="t('werewolf.recordSpeechPlaceholder')" />
        <button type="button" @click="recordSpeech">{{ t("werewolf.recordSpeech") }}</button>
      </div>
    </section>

    <section v-if="godView" class="god-card">
      <h3>{{ t("werewolf.godView") }}</h3>
      <pre>{{ JSON.stringify(godView, null, 2) }}</pre>
    </section>

    <WerewolfGameRoom
      v-if="simulationId"
      :state="state"
      :god-view="godView"
      :events="events"
      :conversation="conversation"
      :live-status="liveStatus"
      @god-start="startGodMode"
      @god-advance="advanceGodMode"
      @start-vote="startHostedVote"
      @generate-speech="generateSpeech"
      @generate-vote="generateVote"
      @generate-night="generateNightAction"
      @refresh-conversation="loadConversation"
      @live="startLiveStream"
    />

    <WerewolfTimeline :events="events" />
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.werewolf-console { margin-top: 24px; display: grid; gap: 18px; }
.console-header, .state-card, .manual-panel, .god-card, .live-panel { padding: 22px; border: 1px solid #dce3ed; border-radius: 16px; background: #fff; }
.console-header { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; }
.eyebrow { color: #7c3aed; font-size: 12px; font-weight: 800; letter-spacing: .16em; }
h2, h3 { margin: 0 0 8px; color: #172033; line-height: 1.25; }
h2 { font-size: 28px; }
h2 span, h3 span { color: #526174; font-size: .72em; }
p { margin: 0; color: #667085; line-height: 1.6; }
.simulation-id { max-width: 360px; padding: 12px; border-radius: 12px; background: #f4f0ff; color: #57438d; word-break: break-all; }
.live-panel { display: grid; gap: 14px; background: linear-gradient(145deg, #fff 55%, #f4f0ff); }
.setup-grid, .manual-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.speech-grid { display: grid; grid-template-columns: 120px 1fr auto; gap: 12px; align-items: stretch; }
label { display: grid; gap: 6px; color: #475467; font-size: 13px; font-weight: 750; }
.check { display: flex; gap: 8px; align-items: center; padding: 11px; border: 1px solid #dce3ed; border-radius: 10px; background: #fff; }
input, select, textarea { width: 100%; padding: 10px 11px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; }
textarea { min-height: 46px; resize: vertical; }
.roles-preview { display: flex; flex-wrap: wrap; gap: 8px; }
.roles-preview span { padding: 8px 10px; border-radius: 999px; background: #eef4ff; color: #244589; font-size: 13px; }
.actions { display: flex; flex-wrap: wrap; gap: 10px; }
button { min-height: 42px; padding: 10px 13px; border: 1px solid #2563eb; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }
button:disabled { cursor: not-allowed; opacity: .5; }
.state-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; color: #475467; }
.error { padding: 12px; border: 1px solid #f0b4ae; border-radius: 12px; background: #fff5f5; color: #b42318; white-space: pre-line; }
pre { max-height: 420px; overflow: auto; padding: 14px; border-radius: 10px; background: #101828; color: #e5e7eb; font-size: 12px; line-height: 1.5; }
@media (max-width: 900px) {
  .console-header { flex-direction: column; }
  .setup-grid, .manual-grid, .state-grid, .speech-grid { grid-template-columns: 1fr; }
}
</style>
