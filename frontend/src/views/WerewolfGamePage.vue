<script setup>
import { onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import WerewolfGameRoom from "../components/WerewolfGameRoom.vue";
import { apiFetch, apiRequest } from "../utils/api.js";

const route = useRoute();
const router = useRouter();
const simulationId = ref(route.params.simulationId);
const state = ref(null);
const godView = ref(null);
const conversation = ref([]);
const events = ref([]);
const errorMessage = ref("");
const liveStatus = ref("idle");
const isLive = ref(false);
const privateChat = ref(null);
const privateChatLoading = ref(false);
const thinkingSeats = ref([]);
const contextInspector = ref(null);
let streamAbortController = null;

watch(
  () => route.params.simulationId,
  async (id) => {
    simulationId.value = id;
    await restoreGame();
  },
);

onMounted(restoreGame);

async function restoreGame() {
  if (!simulationId.value) return;
  errorMessage.value = "";
  try {
    await Promise.all([refreshState(), loadGodView(), loadConversation(), loadEvents()]);
  } catch (error) {
    errorMessage.value = "Simulation not found.\n未找到该模拟房间。";
  }
}

async function refreshState() {
  state.value = await apiRequest(`/api/werewolf/${simulationId.value}/state`);
}

async function loadGodView() {
  godView.value = await apiRequest(`/api/werewolf/${simulationId.value}/god-view`);
  conversation.value = godView.value.conversation || conversation.value;
}

async function loadConversation() {
  conversation.value = await apiRequest(`/api/werewolf/${simulationId.value}/conversation`);
}

async function loadEvents() {
  events.value = await apiRequest(`/api/werewolf/${simulationId.value}/events`);
}

async function startGodMode() {
  await apiRequest(`/api/werewolf/${simulationId.value}/god/start`, { method: "POST" });
  await restoreGame();
}

async function advanceGodMode() {
  await apiRequest(`/api/werewolf/${simulationId.value}/god/advance`, { method: "POST" });
  await restoreGame();
}

async function startHostedVote() {
  await apiRequest(`/api/werewolf/${simulationId.value}/vote/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ start_seat: 1, direction: "clockwise" }),
  });
  await restoreGame();
}

async function generateSpeech() {
  liveStatus.value = "Seat thinking... / 玩家正在思考...";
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
  liveStatus.value = "Voting... / 正在投票...";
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
  liveStatus.value = "Night actions... / 正在处理夜晚行动...";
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
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/god-message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      message_type: "GOD_MESSAGE",
      speaker: "God / 上帝",
      content,
    }),
  });
  await restoreGame();
}

async function generatePublicSpeech(seatNumber) {
  startThinkingSeat(seatNumber);
  liveStatus.value = `Seat ${seatNumber} thinking... / ${seatNumber}号正在思考...`;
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
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chat.id}?god=true`);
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
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chat.id}?god=true`);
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
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chat.id}?god=true`);
  } finally {
    privateChatLoading.value = false;
  }
}

async function sendPrivateMessage({ chatId, content }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/private-chat/${chatId}/god-message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      speaker: "God / 上帝",
      content,
      god: true,
    }),
  });
  privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chatId}?god=true`);
  await loadEvents();
}

async function generatePrivateAiReply({ chatId, seat }) {
  if (seat) startThinkingSeat(seat);
  liveStatus.value = `Seat ${seat || ""} thinking... / 正在思考...`;
  try {
    const result = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/private-chat/${chatId}/ai-reply`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ seat }),
    });
    handleGenerationResult(result);
    privateChat.value = await apiRequest(`/api/werewolf/${simulationId.value}/private-chat/${chatId}?god=true`);
  } catch (error) {
    showGenerationError(error, seat);
  } finally {
    if (seat) stopThinkingSeat(seat);
    await restoreGame();
  }
}

async function setSoftPhase({ phase, customStage }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/soft-phase`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ phase, custom_stage: customStage || "" }),
  });
  await restoreGame();
}

async function queueNext() {
  const currentSeat = state.value?.conversation_v5?.temporary_queue?.current;
  if (currentSeat) startThinkingSeat(currentSeat);
  try {
    const result = await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/next`, { method: "POST" });
    handleGenerationResult(result?.message || result);
    if (result?.failures?.length) {
      liveStatus.value = result.all_failed
        ? "All remaining players failed to generate responses. / 所有剩余玩家均发言失败。"
        : `${result.failures.length} player(s) failed; queue continued. / ${result.failures.length}位玩家失败，队列已继续。`;
    }
  } catch (error) {
    showGenerationError(error, currentSeat);
  } finally {
    clearAllThinkingSeats();
    await restoreGame();
  }
}

async function queueSkip() {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/skip`, { method: "POST" });
  await restoreGame();
}

async function queueStop() {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/queue/stop`, { method: "POST" });
  await restoreGame();
}

async function startV5Vote({ voters } = {}) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/vote/start`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voters: voters || [] }),
  });
  await restoreGame();
}

async function collectV5Votes({ voters } = {}) {
  liveStatus.value = "Collecting AI votes... / 正在收集AI投票...";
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
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/mark-dead`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seat, reason: "god_recorded" }),
  });
  await restoreGame();
}

async function markAlive({ seat }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/mark-alive`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ seat, reason: "god_recorded" }),
  });
  await restoreGame();
}

async function recordWolfKill({ actorSeat, target }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/wolf-kill`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actor_seat: actorSeat, target }),
  });
  await restoreGame();
}

async function recordSeerCheck({ actorSeat, target }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/seer-check`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actor_seat: actorSeat, target }),
  });
  await restoreGame();
}

async function recordWitchAction({ actorSeat, actionType, target }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/record/witch-action`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actor_seat: actorSeat, action_type: actionType, target }),
  });
  await restoreGame();
}

async function confirmGameEnd({ winningTeam }) {
  await apiRequest(`/api/werewolf/${simulationId.value}/conversation-v5/game-end/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ winning_team: winningTeam }),
  });
  await restoreGame();
}

async function loadContextInspector({ seat }) {
  contextInspector.value = await apiRequest(
    `/api/werewolf/${simulationId.value}/conversation-v5/context-inspector/${seat}`,
  );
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
    if (!response.ok || !response.body) throw new Error("Live stream failed.");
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
    if (error.name !== "AbortError") errorMessage.value = error.message || "Live stream failed.";
  } finally {
    isLive.value = false;
    streamAbortController = null;
  }
}

function handleSseFrame(frame) {
  const data = frame
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart())
    .join("\n")
    .trim();
  if (!data) return;
  const event = JSON.parse(data);
  if (event.event_type === "REPLAY_COMPLETE") return;
  events.value = [...events.value, event];
  if (event.event_type === "AI_THINKING") {
    startThinkingSeat(event.payload?.seat_number);
    liveStatus.value = `Seat ${event.payload?.seat_number} thinking... / 正在思考...`;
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
    liveStatus.value = event.payload?.message || "AI generation failed. / AI发言失败。";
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
    liveStatus.value = result.message || "AI generation failed. / AI发言失败。";
  } else if (result?.waiting_for_human) {
    liveStatus.value = `Seat ${result.seat_number} waiting for human input. / ${result.seat_number}号等待真人输入。`;
  } else {
    liveStatus.value = "AI generation completed. / AI发言完成。";
  }
}

function showGenerationError(error, seatNumber = null) {
  liveStatus.value = seatNumber
    ? `Seat ${seatNumber} failed to generate. / ${seatNumber}号发言失败。`
    : "AI generation failed. / AI发言失败。";
}
</script>

<template>
  <main class="game-page">
    <section class="shell">
      <nav class="breadcrumb">
        Home / Simulation / Werewolf / Game {{ simulationId }}<br />
        首页 / 模拟模式 / 狼人杀 / 游戏 {{ simulationId }}
      </nav>

      <div v-if="errorMessage" class="not-found">
        <p>{{ errorMessage }}</p>
        <button type="button" @click="router.push('/simulation/werewolf')">
          Back to Werewolf Lobby / 返回狼人杀大厅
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
          @close-private-chat="privateChat = null"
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
