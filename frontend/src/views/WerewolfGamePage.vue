<script setup>
import { onMounted, onUnmounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import WerewolfGameRoom from "../components/WerewolfGameRoom.vue";
import { apiFetch, apiRequest } from "../utils/api.js";
import { safeText } from "../utils/i18nSafe.js";

const route = useRoute();
const router = useRouter();
const { t } = useI18n();
const simulationId = ref(route.params.simulationId);
const state = ref({});
const godView = ref({});
const conversation = ref([]);
const events = ref([]);
const errorMessage = ref("");
const liveStatus = ref("idle");
const isLive = ref(false);
const privateChat = ref(null);
const privateChatLoading = ref(false);
const thinkingSeats = ref([]);
const contextInspector = ref(null);
const activePrivateChatId = ref(null);
let streamAbortController = null;

watch(
  () => route.params.simulationId,
  async (id) => {
    simulationId.value = id;
    await restoreGame();
  },
);

onMounted(restoreGame);
onUnmounted(() => {
  stopLiveStream();
  clearAllThinkingSeats();
});

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

function seatByNumber(seatNumber) {
  return asArray(godView.value?.seats).find((seat) => Number(seat.seat_number) === Number(seatNumber));
}

function isSeatAlive(seatNumber) {
  const normalized = Number(seatNumber);
  if (asArray(state.value?.dead_players).includes(normalized)) return false;
  if (asArray(state.value?.alive_players).includes(normalized)) return true;
  const seat = seatByNumber(normalized);
  return seat?.alive !== false;
}

function isSeatHuman(seatNumber) {
  const seat = seatByNumber(seatNumber);
  return seat?.player_type === "HUMAN" || seat?.playerType === "HUMAN";
}

function autoReplySeatsForChat(chat) {
  return asArray(chat?.participants)
    .map((seat) => Number(seat))
    .filter((seat) => seat && isSeatAlive(seat) && !isSeatHuman(seat))
    .sort((first, second) => first - second);
}

function appendLocalPrivateMessages(chatId, messages) {
  if (!privateChat.value || privateChat.value.id !== chatId) return;
  privateChat.value = {
    ...privateChat.value,
    messages: [
      ...asArray(privateChat.value.messages).filter((message) => !message.local_auto_status),
      ...messages,
    ],
  };
}

function clearLocalPrivateStatus(chatId) {
  if (!privateChat.value || privateChat.value.id !== chatId) return;
  privateChat.value = {
    ...privateChat.value,
    messages: asArray(privateChat.value.messages).filter((message) => !message.local_auto_status),
  };
}

function closePrivateChat() {
  activePrivateChatId.value = null;
  privateChat.value = null;
}

function showActionError(error, fallback = t("werewolf.actionFailed")) {
  console.error("[Werewolf UI]", error);
  errorMessage.value = error instanceof Error ? safeText(error.message) : fallback;
}

async function restoreGame() {
  if (!simulationId.value) return;
  errorMessage.value = "";
  try {
    await Promise.all([refreshState(), loadGodView(), loadConversation(), loadEvents()]);
  } catch (error) {
    console.error("[Werewolf UI] restore failed", error);
    errorMessage.value = t("werewolf.simulationNotFound");
  }
}

async function refreshState() {
  try {
    const nextState = await apiRequest(`/api/werewolf/${simulationId.value}/state`);
    state.value = nextState && typeof nextState === "object" ? nextState : {};
  } catch (error) {
    showActionError(error);
  }
}

async function loadGodView() {
  try {
    const nextGodView = await apiRequest(`/api/werewolf/${simulationId.value}/god-view`);
    godView.value = nextGodView && typeof nextGodView === "object" ? nextGodView : {};
    conversation.value = asArray(godView.value?.conversation).length
      ? asArray(godView.value.conversation)
      : conversation.value;
  } catch (error) {
    showActionError(error);
  }
}

async function loadConversation() {
  try {
    conversation.value = asArray(await apiRequest(`/api/werewolf/${simulationId.value}/conversation`));
  } catch (error) {
    showActionError(error);
  }
}

async function loadEvents() {
  try {
    events.value = asArray(await apiRequest(`/api/werewolf/${simulationId.value}/events`));
  } catch (error) {
    showActionError(error);
  }
}

async function startGodMode() {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/god/start`, { method: "POST" });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function advanceGodMode() {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/god/advance`, { method: "POST" });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function startHostedVote() {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/vote/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_seat: 1, direction: "clockwise" }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function generateSpeech() {
  liveStatus.value = t("werewolf.seatThinking", { seat: "" });
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/speaker/next`, { method: "POST" });
  } catch (error) {
    showGenerationError(error);
  } finally {
    clearAllThinkingSeats();
    await restoreGame();
  }
}

async function generateVote() {
  liveStatus.value = t("werewolf.votingStatus");
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/ai-vote/start`, { method: "POST" });
  } catch (error) {
    showGenerationError(error);
  } finally {
    clearAllThinkingSeats();
    await restoreGame();
  }
}

async function generateNightAction() {
  liveStatus.value = t("werewolf.nightActionsStatus");
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/night-action/start`, { method: "POST" });
  } catch (error) {
    showGenerationError(error);
  } finally {
    clearAllThinkingSeats();
    await restoreGame();
  }
}

async function sendGodMessage(content) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/god-message`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message_type: "GOD_MESSAGE",
        speaker: "God",
        content,
      }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function generatePublicSpeech(seatNumber) {
  startThinkingSeat(seatNumber);
  liveStatus.value = t("werewolf.seatThinking", { seat: seatNumber });
  try {
    const result = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/public-speech/${seatNumber}`, {
      method: "POST",
    });
    handleGenerationResult(result?.message || result);
  } catch (error) {
    showGenerationError(error, seatNumber);
  } finally {
    stopThinkingSeat(seatNumber);
    await restoreGame();
  }
}

async function openPrivateChat({ seatNumber }) {
  privateChatLoading.value = true;
  try {
    const chat = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/private-chat/seat/${seatNumber}`, {
      method: "POST",
    });
    activePrivateChatId.value = chat.id;
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chat.id}?god=true`);
  } catch (error) {
    showActionError(error);
  } finally {
    privateChatLoading.value = false;
  }
}

async function openWolfChat() {
  privateChatLoading.value = true;
  try {
    const chat = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/wolf-chat`, {
      method: "POST",
    });
    activePrivateChatId.value = chat.id;
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chat.id}?god=true`);
  } catch (error) {
    showActionError(error);
  } finally {
    privateChatLoading.value = false;
  }
}

async function openRoleChat(roleId) {
  privateChatLoading.value = true;
  try {
    const chat = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/role-chat/${roleId}`, {
      method: "POST",
    });
    activePrivateChatId.value = chat.id;
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chat.id}?god=true`);
  } catch (error) {
    showActionError(error);
  } finally {
    privateChatLoading.value = false;
  }
}

async function sendPrivateMessage({ chatId, content }) {
  const localTimestamp = new Date().toISOString();
  const localThinking = autoReplySeatsForChat(privateChat.value).map((seat) => ({
    id: `local-thinking-${chatId}-${seat}-${Date.now()}`,
    simulation_id: simulationId.value,
    chat_id: chatId,
    speaker: `Seat ${seat}`,
    speaker_seat: seat,
    content: t("werewolf.seatThinking", { seat }),
    source: "system",
    local_auto_status: "thinking",
    created_at: localTimestamp,
  }));
  appendLocalPrivateMessages(chatId, [
    {
      id: `local-god-${chatId}-${Date.now()}`,
      simulation_id: simulationId.value,
      chat_id: chatId,
      speaker: "God",
      speaker_seat: null,
      content,
      source: "human",
      local_auto_status: "sent",
      created_at: localTimestamp,
    },
    ...localThinking,
  ]);
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/private-chat/${chatId}/god-message`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        speaker: "God",
        content,
        god: true,
      }),
    });
    if (activePrivateChatId.value === chatId || privateChat.value?.id === chatId) {
      privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chatId}?god=true`);
    }
    await loadEvents();
  } catch (error) {
    clearLocalPrivateStatus(chatId);
    showActionError(error);
  }
}

async function generatePrivateAiReply({ chatId, seat }) {
  if (seat) startThinkingSeat(seat);
  liveStatus.value = t("werewolf.seatThinking", { seat: seat || "" });
  try {
    const result = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/private-chat/${chatId}/ai-reply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seat }),
    });
    handleGenerationResult(result);
    if (activePrivateChatId.value === chatId || privateChat.value?.id === chatId) {
      privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chatId}?god=true`);
    }
  } catch (error) {
    showGenerationError(error, seat);
  } finally {
    if (seat) stopThinkingSeat(seat);
    await restoreGame();
  }
}

async function setSoftPhase({ phase, customStage }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/soft-phase`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phase, custom_stage: customStage || "" }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function queueNext() {
  const currentSeat = state.value?.conversation_v5?.temporary_queue?.current;
  if (currentSeat) startThinkingSeat(currentSeat);
  try {
    const result = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/next`, { method: "POST" });
    handleGenerationResult(result?.message || result);
    if (result?.failures?.length) {
      liveStatus.value = result.all_failed
        ? t("werewolf.allFailed")
        : t("werewolf.partialFailed", { count: result.failures.length });
    }
  } catch (error) {
    showGenerationError(error, currentSeat);
  } finally {
    clearAllThinkingSeats();
    await restoreGame();
  }
}

async function queueStart({ startSeat, direction }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_seat: startSeat, direction }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function queueSkip() {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/skip`, { method: "POST" });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function queueStop() {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/stop`, { method: "POST" });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function startV5Vote({ voters } = {}) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/vote/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voters: voters || [] }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function collectV5Votes({ voters } = {}) {
  liveStatus.value = t("werewolf.collectingVotes");
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/vote/ai`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voters: voters || [] }),
    });
  } catch (error) {
    showGenerationError(error);
  } finally {
    clearAllThinkingSeats();
    await restoreGame();
  }
}

async function markDead({ seat }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/mark-dead`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seat, reason: "god_recorded" }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function markAlive({ seat }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/mark-alive`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seat, reason: "god_recorded" }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function recordWolfKill({ actorSeat, target }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/wolf-kill`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor_seat: actorSeat, target }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function recordSeerCheck({ actorSeat, target }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/seer-check`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor_seat: actorSeat, target }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function recordWitchAction({ actorSeat, actionType, target }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/witch-action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor_seat: actorSeat, action_type: actionType, target }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function recordGuardProtect({ actorSeat, target }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/guard-protect`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor_seat: actorSeat, target }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function grantSheriffBadge({ seat }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/sheriff/badge`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "grant", seat }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function destroySheriffBadge() {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/sheriff/badge`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "destroy" }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function confirmGameEnd({ winningTeam }) {
  try {
    await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/game-end/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ winning_team: winningTeam }),
    });
    await restoreGame();
  } catch (error) {
    showActionError(error);
  }
}

async function loadContextInspector({ seat }) {
  try {
    const inspector = await apiRequest(
      `/api/werewolf/${simulationId.value}/conversation-v5/context-inspector/${seat}`,
    );
    contextInspector.value = inspector && typeof inspector === "object" ? inspector : null;
  } catch (error) {
    showActionError(error);
  }
}

async function startLiveStream() {
  if (isLive.value) return;
  isLive.value = true;
  streamAbortController = new AbortController();
  try {
    const response = await apiFetch(
      `/api/werewolf/${simulationId.value}/events/stream?from_index=${events.value.length}&follow=true&timeout_seconds=120`,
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
  } catch (error) {
    if (error.name !== "AbortError") {
      console.error("[Werewolf UI] live stream failed", error);
      errorMessage.value = safeText(error.message) || t("werewolf.liveStreamFailed");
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
  let event;
  try {
    event = JSON.parse(data);
  } catch (error) {
    console.error("[Werewolf UI] invalid SSE frame", error, frame);
    return;
  }
  if (event.event_type === "REPLAY_COMPLETE") return;
  events.value = [...events.value, event];
  if (event.event_type === "AI_THINKING") {
    startThinkingSeat(event.payload?.seat_number);
    liveStatus.value = t("werewolf.seatThinking", { seat: event.payload?.seat_number });
  }
  if (
    event.event_type === "PLAYER_SPEECH"
    || event.event_type === "AI_GENERATION_FAILED"
    || event.event_type === "AI_GENERATION_COMPLETED"
  ) {
    stopThinkingSeat(event.payload?.seat_number);
  }
  if (event.event_type === "PLAYER_SPEECH") {
    loadConversation();
  }
  if (event.event_type === "AI_GENERATION_FAILED") {
    liveStatus.value = event.payload?.message || t("werewolf.aiGenerationFailed");
  }
}

function startThinkingSeat(seatNumber) {
  const normalized = Number(seatNumber || 0);
  if (!normalized) return;
  thinkingSeats.value = [...new Set([...thinkingSeats.value, normalized])];
}

function stopThinkingSeat(seatNumber) {
  const normalized = Number(seatNumber || 0);
  if (!normalized) return;
  thinkingSeats.value = thinkingSeats.value.filter((item) => item !== normalized);
}

function clearAllThinkingSeats() {
  thinkingSeats.value = [];
}

function handleGenerationResult(result) {
  if (result?.failed) {
    liveStatus.value = result.message || t("werewolf.aiGenerationFailed");
  } else if (result?.waiting_for_human) {
    liveStatus.value = t("werewolf.humanWaiting", { seat: result.seat_number });
  } else {
    liveStatus.value = t("werewolf.aiGenerationCompleted");
  }
}

function showGenerationError(error, seatNumber = null) {
  console.error("[Werewolf UI] generation failed", error);
  liveStatus.value = seatNumber
    ? t("werewolf.seatFailed", { seat: seatNumber })
    : t("werewolf.aiGenerationFailed");
}
</script>

<template>
  <main class="game-page">
    <section class="shell">
      <nav class="breadcrumb">
        {{ t("werewolf.gameBreadcrumb", { id: simulationId }) }}
      </nav>

      <div v-if="errorMessage" class="not-found">
        <p>{{ safeText(errorMessage) }}</p>
        <button type="button" @click="router.push('/simulation/werewolf')">
          {{ t("werewolf.backToLobby") }}
        </button>
      </div>

      <template v-else>
        <WerewolfGameRoom
          :state="state"
          :god-view="godView"
          :events="events"
          :conversation="conversation"
          :live-status="liveStatus"
          :private-chat="privateChat"
          :private-chat-loading="privateChatLoading"
          :thinking-seats="thinkingSeats"
          :context-inspector="contextInspector"
          @god-start="startGodMode"
          @god-advance="advanceGodMode"
          @start-vote="startHostedVote"
          @generate-speech="generateSpeech"
          @generate-vote="generateVote"
          @generate-night="generateNightAction"
          @refresh-conversation="loadConversation"
          @live="startLiveStream"
          @send-god-message="sendGodMessage"
          @generate-public-speech="generatePublicSpeech"
          @open-private-chat="openPrivateChat"
          @open-wolf-chat="openWolfChat"
          @open-role-chat="openRoleChat"
          @send-private-message="sendPrivateMessage"
          @private-ai-reply="generatePrivateAiReply"
          @close-private-chat="closePrivateChat"
          @queue-start="queueStart"
          @queue-next="queueNext"
          @queue-skip="queueSkip"
          @queue-stop="queueStop"
          @set-soft-phase="setSoftPhase"
          @start-v5-vote="startV5Vote"
          @collect-v5-votes="collectV5Votes"
          @load-context-inspector="loadContextInspector"
          @mark-dead="markDead"
          @mark-alive="markAlive"
          @record-wolf-kill="recordWolfKill"
          @record-seer-check="recordSeerCheck"
          @record-witch-action="recordWitchAction"
          @record-guard-protect="recordGuardProtect"
          @grant-sheriff-badge="grantSheriffBadge"
          @destroy-sheriff-badge="destroySheriffBadge"
          @confirm-game-end="confirmGameEnd"
        />
      </template>
    </section>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }

.game-page {
  min-height: 100vh;
  width: 100%;
  max-width: 100vw;
  overflow-x: hidden;
  padding: 34px 18px;
  background: #f4f6fa;
  color: #152033;
  font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif;
}

.shell {
  width: min(1220px, 100%);
  max-width: 100%;
  margin: 0 auto;
  overflow-x: hidden;
}

.breadcrumb {
  margin-bottom: 16px;
  color: #667085;
  font-size: 13px;
  line-height: 1.45;
}

.not-found {
  display: grid;
  gap: 14px;
  padding: 24px;
  border: 1px solid #f0b4ae;
  border-radius: 16px;
  background: #fff5f5;
  color: #b42318;
}

button {
  justify-self: start;
  min-height: 42px;
  padding: 9px 13px;
  border: 1px solid #7c3aed;
  border-radius: 9px;
  background: #7c3aed;
  color: #fff;
  font: inherit;
  font-weight: 750;
  cursor: pointer;
}
</style>
