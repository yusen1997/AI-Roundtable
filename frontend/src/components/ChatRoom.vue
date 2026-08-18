<script setup>
import { nextTick, ref, watch } from "vue";
import SessionHistory from "./SessionHistory.vue";
import ModelIcon from "./ModelIcon.vue";
import { apiFetch } from "../utils/api.js";

const props = defineProps({
  participants: { type: Array, required: true },
  models: { type: Array, default: () => [] },
  loadingParticipants: { type: Boolean, default: false },
});
defineEmits(["back"]);

const sessionId = ref("");
const session = ref(null);
const messages = ref([]);
const message = ref("");
const isCreating = ref(false);
const isSending = ref(false);
const thinkingSpeaker = ref("");
const errorMessage = ref("");
const errorDetail = ref("");

function insertMention(name) {
  const mention = `@${name}`;
  const current = message.value.trimStart();
  if (current.toLowerCase().startsWith(mention.toLowerCase())) return;
  message.value = `${mention} ${current}`;
}

function mentionLabel(model) {
  return model.is_custom ? String(model.id).replace(":", "") : model.name;
}

function modelMetadata(participant) {
  return props.models.find((model) => model.id === participant.model) || {};
}

function actualTemperature(participant) {
  const capability = modelMetadata(participant).capabilities?.temperature;
  return capability?.mode === "fixed"
    ? capability.value
    : participant.temperature ?? capability?.default ?? 0.7;
}

async function responseError(response) {
  const text = await response.text();
  try {
    const data = JSON.parse(text);
    return data.detail || text;
  } catch {
    return text || `Request failed: ${response.status}`;
  }
}

async function createRoom() {
  if (sessionId.value || isCreating.value || props.participants.length === 0) return;
  isCreating.value = true;
  errorMessage.value = "";
  errorDetail.value = "";

  try {
    const response = await apiFetch("/api/chatroom/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ participants: props.participants }),
    });
    if (!response.ok) throw new Error(await responseError(response));

    const created = await response.json();
    sessionId.value = created.session_id;

    const historyResponse = await apiFetch(`/api/session/${sessionId.value}`);
    if (!historyResponse.ok) throw new Error(await responseError(historyResponse));
    const history = await historyResponse.json();
    session.value = history.session;
    messages.value = history.messages;
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : "Failed to create the chat room.\n创建群聊失败。";
  } finally {
    isCreating.value = false;
  }
}

watch(
  () => props.participants,
  () => createRoom(),
  { immediate: true, deep: true },
);

async function sendMessage() {
  const cleanMessage = message.value.trim();
  if (!cleanMessage || !sessionId.value || isSending.value) return;

  errorMessage.value = "";
  errorDetail.value = "";
  isSending.value = true;
  message.value = "";
  messages.value.push({
    session_id: sessionId.value,
    speaker: "user",
    role: "user",
    content: cleanMessage,
    round_number: null,
    message_type: "chat",
    timestamp: new Date().toISOString(),
  });

  try {
    console.debug("[CHATROOM UI] sending message", { sessionId: sessionId.value, message: cleanMessage });
    const response = await apiFetch(`/api/chatroom/${sessionId.value}/message/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ message: cleanMessage }),
    });
    if (!response.ok) throw new Error(await responseError(response));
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
      for (const frame of frames) {
        const data = frame.split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart()).join("\n").trim();
        if (!data) continue;
        const event = JSON.parse(data);
        console.debug("[CHATROOM UI] SSE event", event);
        if (event.type === "status") thinkingSpeaker.value = event.speaker;
        if (event.type === "token") {
          let streamingMessage = messages.value.findLast(
            (item) => item._streaming && item.speaker === event.speaker,
          );
          if (!streamingMessage) {
            streamingMessage = {
              session_id: sessionId.value,
              speaker: event.speaker,
              role: "assistant",
              content: "",
              round_number: null,
              message_type: "chat",
              timestamp: new Date().toISOString(),
              _streaming: true,
            };
            messages.value.push(streamingMessage);
          }
          streamingMessage.content += event.content || "";
          await nextTick();
        }
        if (event.type === "done" && event.message) {
          const index = messages.value.findIndex(
            (item) => item._streaming && item.speaker === event.speaker,
          );
          if (index >= 0) messages.value.splice(index, 1, event.message);
          else messages.value.push(event.message);
          thinkingSpeaker.value = "";
          await nextTick();
        }
        if (event.type === "error") {
          const index = messages.value.findIndex(
            (item) => item._streaming && item.speaker === event.speaker,
          );
          if (index >= 0 && !messages.value[index].content) messages.value.splice(index, 1);
          errorMessage.value = `${event.speaker}: ${event.message}`;
          errorDetail.value = event.error_detail || "";
          thinkingSpeaker.value = "";
        }
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) {
      const data = buffer.split(/\r?\n/)
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart()).join("\n").trim();
      if (data) {
        const event = JSON.parse(data);
        console.debug("[CHATROOM UI] SSE final event", event);
        if (event.type === "done" && event.message) messages.value.push(event.message);
      }
    }
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : "Failed to send the group message.\n发送群聊消息失败。";
  } finally {
    thinkingSpeaker.value = "";
    isSending.value = false;
  }
}
</script>

<template>
  <main class="chat-page">
    <section class="chat-shell">
      <header class="page-header">
        <button type="button" class="back-button" :disabled="isSending" @click="$emit('back')">← Modes / 返回模式</button>
        <div class="title-row">
          <div><span class="eyebrow">OPEN CONVERSATION</span><h1>AI Group Chat<br /><small>AI群聊</small></h1><p>Every AI participant responds in sequence.<br />每个AI参与者将依次回复。</p></div>
          <span v-if="sessionId" class="session-badge">Session / 会话<br />{{ sessionId }}</span>
        </div>
      </header>

      <p v-if="isCreating || loadingParticipants" class="state">Creating chat room...<br />正在创建群聊……</p>
      <p v-else-if="!participants.length" class="error">No AI participants are available.<br />没有可用的AI参与者。</p>
      <p v-if="errorMessage" class="error">{{ errorMessage }}</p>
      <details v-if="errorDetail" class="error-details">
        <summary>Details / 技术详情</summary>
        <pre>{{ errorDetail }}</pre>
      </details>
      <p v-if="thinkingSpeaker" class="thinking"><span class="spinner" />{{ thinkingSpeaker }} is thinking... / {{ thinkingSpeaker }} 正在思考……</p>

      <template v-if="session">
        <section class="ai-roster">
          <article v-for="(participant, index) in session.participants" :key="`${participant.model}-${index}`" class="ai-card">
            <ModelIcon :model="modelMetadata(participant)" :model-id="participant.model" :size="42" />
            <div class="ai-card-body">
              <h2>{{ modelMetadata(participant).name || participant.model }} <em v-if="modelMetadata(participant).is_custom">Custom</em></h2>
              <dl>
                <div><dt>Model / 模型</dt><dd>{{ participant.model }}</dd></div>
                <div><dt>Persona / 角色</dt><dd>{{ participant.persona_id || participant.persona_type || 'analyst' }}</dd></div>
                <div><dt>Requested T / 请求温度</dt><dd>{{ Number(participant.temperature ?? 0.7).toFixed(1) }}</dd></div>
                <div><dt>Actual T / 实际温度</dt><dd>{{ Number(actualTemperature(participant)).toFixed(1) }}</dd></div>
              </dl>
            </div>
          </article>
        </section>
        <SessionHistory :session="session" :messages="messages" :models="models" group-chat />

        <form class="composer" @submit.prevent="sendMessage">
          <label for="chatroom-message">Message / 消息</label>
          <div class="mention-help">
            <span>You can mention AI participants: @DeepSeek @Kimi @all<br />输入 @ 可以指定AI回复：@DeepSeek @Kimi @all</span>
            <div class="mention-buttons">
              <button v-for="model in models" :key="model.id" type="button" :disabled="isSending" @click="insertMention(mentionLabel(model))">@{{ model.name }}</button>
              <button type="button" :disabled="isSending" @click="insertMention('all')">@All</button>
            </div>
          </div>
          <textarea id="chatroom-message" v-model="message" placeholder="Write a message to the AI group...&#10;向AI群聊发送消息……" :disabled="isSending" @keydown.ctrl.enter="sendMessage" @keydown.meta.enter="sendMessage" />
          <div class="composer-footer">
            <span v-if="isSending">AI participants are responding sequentially...<br />AI参与者正在依次回复……</span>
            <span v-else>Ctrl/⌘ + Enter to send<br />按Ctrl/⌘ + Enter发送</span>
            <button type="submit" :disabled="isSending || !message.trim()">{{ isSending ? "Responding... / 回复中……" : "Send / 发送" }}</button>
          </div>
        </form>
      </template>
    </section>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.chat-page { min-height: 100vh; padding: 36px 18px; background: radial-gradient(circle at 12% 0%, #e8f0ff, transparent 34%), #f3f5f8; color: #172033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }.chat-shell { width: min(1050px, 100%); display: grid; gap: 18px; margin: 0 auto; padding: 30px; border: 1px solid #dce3ed; border-radius: 18px; background: #fff; box-shadow: 0 12px 38px rgb(25 45 75 / 7%); }
.page-header { display: grid; gap: 22px; }.back-button { justify-self: start; padding: 8px 12px; border: 1px solid #d5dce7; border-radius: 9px; background: #fff; color: #475467; font: inherit; cursor: pointer; }.title-row { display: flex; justify-content: space-between; gap: 24px; align-items: flex-start; }.eyebrow { color: #2563eb; font-size: 11px; font-weight: 800; letter-spacing: .14em; }h1 { margin: 7px 0 10px; font-size: 36px; line-height: 1.08; }h1 small { color: #526174; font-size: .7em; }.title-row p { margin: 0; color: #667085; line-height: 1.6; }.session-badge { max-width: 270px; padding: 9px 11px; border-radius: 9px; background: #f0f4ff; color: #38558e; font-size: 11px; line-height: 1.45; overflow-wrap: anywhere; }
.composer { display: grid; gap: 9px; padding: 17px; border: 1px solid #ced9ea; border-radius: 12px; background: #f8faff; }.composer label { font-size: 13px; font-weight: 750; }.composer textarea { width: 100%; min-height: 104px; padding: 12px; border: 1px solid #bdc7d5; border-radius: 9px; color: #172033; font: inherit; line-height: 1.55; resize: vertical; }.composer textarea:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }.composer-footer { display: flex; justify-content: space-between; gap: 15px; align-items: center; }.composer-footer span { color: #667085; font-size: 11px; line-height: 1.45; }.composer button { padding: 10px 19px; border: 0; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }.composer button:disabled, .back-button:disabled { cursor: not-allowed; opacity: .5; }.state, .error { margin: 0; padding: 12px 14px; border-radius: 9px; line-height: 1.55; }.state { background: #eff6ff; color: #1e40af; }.error { background: #fef2f2; color: #b42318; white-space: pre-line; }.error-details { margin: 0; padding: 10px 12px; border: 1px solid #fecaca; border-radius: 9px; background: #fff7f7; color: #667085; font-size: 12px; }.error-details summary { cursor: pointer; font-weight: 750; }.error-details pre { margin: 8px 0 0; max-height: 180px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
.mention-help { display: grid; gap: 8px; color: #667085; font-size: 12px; line-height: 1.5; }.mention-buttons { display: flex; flex-wrap: wrap; gap: 7px; }.composer .mention-buttons button { padding: 6px 10px; border: 1px solid #bdcbea; background: #fff; color: #2455b2; font-size: 12px; }
.thinking { display: flex; gap: 9px; align-items: center; margin: 0; padding: 11px 13px; border-radius: 9px; background: #eff6ff; color: #1e40af; }.spinner { width: 15px; height: 15px; border: 2px solid #93c5fd; border-top-color: #2563eb; border-radius: 50%; animation: spin .8s linear infinite; }@keyframes spin { to { transform: rotate(360deg); } }
.ai-roster { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }.ai-card { display: flex; gap: 13px; padding: 15px; border: 1px solid #d5deeb; border-radius: 12px; background: #fbfcff; }.ai-card-body { min-width: 0; flex: 1; }.ai-card h2 { margin: 0 0 9px; font-size: 17px; }.ai-card h2 em { margin-left: 5px; padding: 2px 6px; border-radius: 999px; background: #eef2ff; color: #4338ca; font-size: 10px; font-style: normal; }.ai-card dl { display: grid; gap: 6px; margin: 0; }.ai-card dl div { display: flex; justify-content: space-between; gap: 12px; }.ai-card dt { color: #667085; font-size: 12px; }.ai-card dd { margin: 0; color: #344054; font-size: 12px; font-weight: 700; text-align: right; overflow-wrap: anywhere; }
@media (max-width: 650px) { .chat-page { padding: 14px 9px; }.chat-shell { padding: 20px 14px; }.title-row, .composer-footer { flex-direction: column; }.session-badge { max-width: 100%; }.composer button { width: 100%; } }
</style>
