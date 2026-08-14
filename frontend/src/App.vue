<script setup>
import { computed, onMounted, ref } from "vue";
import ChatRoom from "./components/ChatRoom.vue";
import DiscussionResult from "./components/DiscussionResult.vue";
import DiscussionSettings from "./components/DiscussionSettings.vue";
import ModeSelector from "./components/ModeSelector.vue";
import ParticipantEditor from "./components/ParticipantEditor.vue";
import PasswordGate from "./components/PasswordGate.vue";
import LoginPage from "./components/LoginPage.vue";
import UserNav from "./components/UserNav.vue";
import AccountPage from "./components/AccountPage.vue";
import { apiFetch, clearAuthToken, getAuthToken, setAuthToken } from "./utils/api.js";

const ACCESS_STORAGE_KEY = "ai_roundtable_access";
const passwordVerified = ref(false);
const authChecked = ref(false);
const currentUser = ref(null);
const screen = ref("selector");
const topic = ref("");
const rounds = ref(2);
const discussionStyle = ref("meeting");
const responseStyle = ref("normal");
const models = ref([]);
const participants = ref([]);
const turns = ref([]);
const isLoadingModels = ref(false);
const isRunning = ref(false);
const errorMessage = ref("");
const discussionId = ref("");
const currentSessionId = ref("");
let nextTurnKey = 1;

const selectedParticipants = computed(() =>
  participants.value.filter((participant) => participant.modelId),
);
const moderatorName = computed(() => {
  const moderator = selectedParticipants.value.find(
    (participant) => participant.personaType === "moderator",
  );
  return moderator ? modelById(moderator.modelId)?.name || moderator.modelId : "";
});
function modelById(modelId) {
  return models.value.find((model) => model.id === modelId);
}
function participantPayload(participant, includeModerator = true) {
  return {
    model: participant.modelId,
    temperature: Number(participant.temperature),
    persona_type: includeModerator
      ? participant.personaType || "analyst"
      : participant.personaType === "moderator" ? "analyst" : participant.personaType || "analyst",
    custom_instruction: participant.customInstruction?.trim() || null,
  };
}
const chatParticipants = computed(() =>
  selectedParticipants.value.map((participant) => participantPayload(participant, false)),
);
const expectedTurnCount = computed(
  () => selectedParticipants.value.length * Number(rounds.value || 0),
);
const shouldShowResults = computed(
  () => isRunning.value || turns.value.length > 0 || Boolean(discussionId.value),
);

function participantFromModel(model) {
  return {
    modelId: model.id,
    temperature: model.capabilities?.temperature?.default ?? 0.7,
    personaType: "analyst",
    customInstruction: "",
  };
}

function selectStructured(style) {
  discussionStyle.value = style;
  screen.value = "structured";
  errorMessage.value = "";
}

function returnHome() {
  if (!isRunning.value) screen.value = "selector";
}

async function loadModels() {
  isLoadingModels.value = true;
  errorMessage.value = "";
  try {
    const response = await apiFetch("/api/models");
    if (!response.ok) throw new Error(`Failed to load models: ${response.status}\n加载模型失败：${response.status}`);
    models.value = await response.json();
    if (participants.value.length === 0) participants.value = models.value.map(participantFromModel);
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to load available models.\n加载可用模型失败。";
  } finally {
    isLoadingModels.value = false;
  }
}

function findStreamingTurn(event) {
  return turns.value.findLast(
    (turn) => turn.round_number === event.round_number
      && turn.speaker === event.speaker
      && ["pending", "generating", "thinking"].includes(turn.status),
  );
}

function createStreamingTurn(event) {
  const turn = {
    client_key: `stream-turn-${nextTurnKey++}`,
    round_number: event.round_number,
    speaker: event.speaker,
    status: "generating",
    truncated: false,
    message: { role: "assistant", speaker: event.speaker, content: "" },
  };
  turns.value.push(turn);
  return turn;
}

function handleStreamEvent(event) {
    if (event.type === "status") {
      const existing = findStreamingTurn(event);
      if (existing) existing.status = event.status || "generating";
      else createStreamingTurn(event);
    } else if (event.type === "token") {
      const turn = findStreamingTurn(event) || createStreamingTurn(event);
      turn.message.content += event.content || "";
    } else if ((event.type === "done" || event.type === "summary" || event.type === "error") && event.turn) {
      if (event.type === "summary") event.turn.is_summary = true;
      const existing = findStreamingTurn(event.turn);
      if (existing) {
        const stableKey = existing.client_key;
        Object.assign(existing, event.turn, { client_key: stableKey });
      } else {
        turns.value.push({ ...event.turn, client_key: `stream-turn-${nextTurnKey++}` });
      }
    } else if (event.type === "turn" && event.turn) {
      turns.value.push({ ...event.turn, client_key: `stream-turn-${nextTurnKey++}` });
    } else if (event.type === "discussion_completed") {
      discussionId.value = event.discussion_id || "";
      currentSessionId.value = event.discussion_id || "";
    } else if (event.type === "discussion_started") {
      discussionId.value = event.discussion_id || "";
      currentSessionId.value = event.discussion_id || "";
    } else if (event.round_number && event.speaker) {
      turns.value.push(event);
    }
}

function addSseFrame(frame) {
  const data = frame
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart())
    .join("\n")
    .trim();
  if (!data) return;
  try {
    handleStreamEvent(JSON.parse(data));
  } catch (error) {
    console.error("Failed to parse SSE event / 解析SSE事件失败：", data, error);
    throw new Error("The server returned an invalid streaming response.\n服务器返回了无效的流式响应。");
  }
}

async function getErrorMessage(response) {
  const responseText = await response.text();
  if (!responseText) return `Request failed: ${response.status}\n请求失败：${response.status}`;
  try {
    const data = JSON.parse(responseText);
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return `${data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ")}\n请求参数无效。`;
    return data.message || `Request failed: ${response.status}\n请求失败：${response.status}`;
  } catch {
    return responseText;
  }
}

async function startDiscussion() {
  errorMessage.value = "";
  turns.value = [];
  nextTurnKey = 1;
  discussionId.value = "";
  currentSessionId.value = "";
  const cleanTopic = topic.value.trim();
  const roundCount = Number(rounds.value);

  if (!cleanTopic) {
    errorMessage.value = "Please enter a discussion topic.\n请输入讨论主题。";
    return;
  }
  if (!Number.isInteger(roundCount) || roundCount < 1 || roundCount > 10) {
    errorMessage.value = "Rounds must be an integer between 1 and 10.\n讨论轮数必须是1至10之间的整数。";
    return;
  }
  if (selectedParticipants.value.length === 0) {
    errorMessage.value = "Please add at least one AI participant.\n请至少添加一个AI参与者。";
    return;
  }

  isRunning.value = true;
  try {
    const response = await apiFetch("/api/roundtable/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({
        topic: cleanTopic,
        rounds: roundCount,
        discussion_style: discussionStyle.value,
        response_style: responseStyle.value,
        participants: selectedParticipants.value.map(participantPayload),
      }),
    });

    if (!response.ok) throw new Error(await getErrorMessage(response));
    if (!response.body) throw new Error("Streaming is not supported by this browser.\n当前浏览器不支持流式响应。");

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) addSseFrame(frame);
    }
    buffer += decoder.decode();
    if (buffer.trim()) addSseFrame(buffer);
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to run the discussion.\n运行讨论失败。";
  } finally {
    isRunning.value = false;
  }
}

async function restoreCurrentUser() {
  authChecked.value = false;
  const token = getAuthToken();
  if (!token) {
    currentUser.value = null;
    authChecked.value = true;
    return false;
  }
  try {
    const response = await apiFetch("/api/auth/me");
    if (!response.ok) throw new Error("Invalid session");
    currentUser.value = await response.json();
    return true;
  } catch {
    clearAuthToken();
    currentUser.value = null;
    return false;
  } finally {
    authChecked.value = true;
  }
}

async function handleAuthenticated(token) {
  setAuthToken(token);
  if (await restoreCurrentUser()) {
    screen.value = "selector";
    if (models.value.length === 0) await loadModels();
  }
}

function logout() {
  clearAuthToken();
  currentUser.value = null;
  screen.value = "selector";
}

async function handlePasswordVerified() {
  window.localStorage.setItem(ACCESS_STORAGE_KEY, "true");
  passwordVerified.value = true;
  if (await restoreCurrentUser() && models.value.length === 0) await loadModels();
}

onMounted(async () => {
  passwordVerified.value = window.localStorage.getItem(ACCESS_STORAGE_KEY) === "true";

  // Browser-console test helper: window.resetAIRoundtableAccess()
  window.resetAIRoundtableAccess = () => {
    window.localStorage.removeItem(ACCESS_STORAGE_KEY);
    passwordVerified.value = false;
  };

  if (passwordVerified.value) {
    if (await restoreCurrentUser()) await loadModels();
  }
});
</script>

<template>
  <PasswordGate v-if="!passwordVerified" @verified="handlePasswordVerified" />

  <main v-else-if="!authChecked" class="auth-loading">Checking account... / 正在检查登录状态……</main>

  <LoginPage v-else-if="!currentUser" @authenticated="handleAuthenticated" />

  <template v-else>
    <UserNav :user="currentUser" @account="screen = 'account'" />
    <AccountPage v-if="screen === 'account'" :user="currentUser" :models="models" @back="screen = 'selector'" @logout="logout" />

    <ModeSelector v-else-if="screen === 'selector'" :models="models" :loading-models="isLoadingModels" @select-structured="selectStructured" @select-open="screen = 'open'" />

  <main v-else-if="screen === 'structured'" class="page">
    <section class="panel">
      <header class="page-header">
        <button type="button" class="back-button" :disabled="isRunning" @click="returnHome">← Modes / 返回模式</button>
        <div><h1>Structured Discussion<br /><span>结构化讨论</span></h1><p>Configure a guided multi-AI discussion.<br />配置一场有流程的多AI讨论。</p></div>
      </header>

      <div class="topic-field">
        <label for="topic">Topic<br /><span>讨论主题</span></label>
        <textarea id="topic" v-model="topic" placeholder="Enter a discussion topic...&#10;请输入讨论主题……" :disabled="isRunning" />
      </div>

      <DiscussionSettings v-model:rounds="rounds" v-model:discussion-style="discussionStyle" v-model:response-style="responseStyle" :disabled="isRunning" />
      <ParticipantEditor v-model:participants="participants" :models="models" :disabled="isRunning" :loading="isLoadingModels" />

      <button class="start-button" :disabled="isRunning || isLoadingModels" @click="startDiscussion">
        {{ isRunning ? "Discussion in progress... / 讨论进行中……" : "Start Discussion / 开始讨论" }}
      </button>
      <p v-if="errorMessage" class="error">{{ errorMessage }}</p>
    </section>

    <DiscussionResult :visible="shouldShowResults" :turns="turns" :is-running="isRunning" :session-id="currentSessionId" :discussion-id="discussionId" :expected-turn-count="expectedTurnCount" :models="models" :moderator-name="moderatorName" />
  </main>

    <ChatRoom v-else :participants="chatParticipants" :models="models" :loading-participants="isLoadingModels" @back="returnHome" />
  </template>
</template>

<style scoped>
* { box-sizing: border-box; }
.auth-loading { min-height: 100vh; display: grid; place-items: center; background: #f3f5f8; color: #667085; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.page { min-height: 100vh; padding: 36px 18px; background: #f3f5f8; color: #172033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.panel { max-width: 1200px; margin: 0 auto 24px; padding: 30px; background: #fff; border: 1px solid #dce1e8; border-radius: 16px; text-align: left; box-shadow: 0 8px 30px rgb(20 34 55 / 5%); }
.page-header { display: grid; gap: 22px; margin-bottom: 28px; }.page-header h1 { margin: 0 0 9px; color: #101828; font-size: 34px; line-height: 1.08; }.page-header h1 span { color: #3567cf; font-size: .68em; }.page-header p { margin: 0; color: #667085; line-height: 1.6; }
.back-button { justify-self: start; padding: 8px 12px; border: 1px solid #d5dce7; border-radius: 9px; background: #fff; color: #475467; font: inherit; cursor: pointer; }
.topic-field { margin-bottom: 24px; }.topic-field label { display: block; margin-bottom: 9px; font-weight: 750; line-height: 1.35; }.topic-field label span { color: #667085; font-size: .88em; }.topic-field textarea { width: 100%; min-height: 118px; padding: 12px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; line-height: 1.55; resize: vertical; }.topic-field textarea:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
.start-button { margin-top: 24px; padding: 12px 20px; border: 0; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }button:disabled { cursor: not-allowed; opacity: .5; }.error { margin-top: 16px; color: #b42318; white-space: pre-line; }
@media (max-width: 650px) { .page { padding: 16px 10px; }.panel { padding: 20px 16px; } }
</style>
