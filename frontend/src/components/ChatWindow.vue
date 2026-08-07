<script setup>
import { ref } from "vue";
import SessionHistory from "./SessionHistory.vue";

const API_BASE_URL = "http://127.0.0.1:8000";
const props = defineProps({
  sessionId: { type: String, required: true },
  session: { type: Object, required: true },
  messages: { type: Array, required: true },
  models: { type: Array, default: () => [] },
});
const emit = defineEmits(["message-added"]);

const message = ref("");
const isSending = ref(false);
const errorMessage = ref("");

async function sendMessage() {
  const cleanMessage = message.value.trim();
  if (!cleanMessage || isSending.value) return;

  errorMessage.value = "";
  isSending.value = true;
  message.value = "";

  const localUserMessage = {
    session_id: props.sessionId,
    speaker: "user",
    role: "user",
    content: cleanMessage,
    round_number: null,
    message_type: "chat",
    timestamp: new Date().toISOString(),
  };
  emit("message-added", localUserMessage);

  try {
    const response = await fetch(`${API_BASE_URL}/api/session/${props.sessionId}/continue`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: cleanMessage }),
    });

    if (!response.ok) {
      const text = await response.text();
      throw new Error(text || `Request failed: ${response.status}`);
    }

    const data = await response.json();
    emit("message-added", data.message);
  } catch (error) {
    errorMessage.value = error instanceof Error
      ? error.message
      : "Failed to continue the discussion.\n继续讨论失败。";
  } finally {
    isSending.value = false;
  }
}
</script>

<template>
  <section class="chat-window">
    <div class="chat-heading">
      <div><span>CONTINUE SESSION</span><h3>Continue Discussion<br /><small>继续讨论</small></h3></div>
      <span class="ai-note">First AI participant replies<br />由首位AI参与者回复</span>
    </div>

    <SessionHistory :session="session" :messages="messages" :models="models" />

    <form class="composer" @submit.prevent="sendMessage">
      <label for="continue-message">Your message / 你的消息</label>
      <textarea
        id="continue-message"
        v-model="message"
        placeholder="Continue the discussion...&#10;继续讨论..."
        :disabled="isSending"
        @keydown.ctrl.enter="sendMessage"
        @keydown.meta.enter="sendMessage"
      />
      <div class="composer-footer">
        <span>Ctrl/⌘ + Enter to send<br />按Ctrl/⌘ + Enter发送</span>
        <button type="submit" :disabled="isSending || !message.trim()">
          {{ isSending ? "Sending... / 发送中……" : "Send / 发送" }}
        </button>
      </div>
    </form>
    <p v-if="errorMessage" class="chat-error">{{ errorMessage }}</p>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.chat-window { display: grid; gap: 16px; padding: 18px; border: 1px solid #bfcfee; border-radius: 14px; background: #f4f7ff; }
.chat-heading { display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; }.chat-heading > div > span { color: #2563eb; font-size: 11px; font-weight: 800; letter-spacing: .12em; }.chat-heading h3 { margin: 5px 0 0; color: #172033; font-size: 20px; line-height: 1.25; }.chat-heading h3 small { color: #526174; font-size: .78em; }.ai-note { color: #667085; font-size: 12px; line-height: 1.45; text-align: right; }
.composer { display: grid; gap: 9px; padding: 16px; border: 1px solid #d3dcec; border-radius: 11px; background: #fff; }.composer label { color: #344054; font-size: 13px; font-weight: 750; }.composer textarea { width: 100%; min-height: 92px; padding: 11px; border: 1px solid #bdc7d5; border-radius: 9px; color: #172033; font: inherit; line-height: 1.55; resize: vertical; }.composer textarea:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }.composer-footer { display: flex; justify-content: space-between; gap: 14px; align-items: center; }.composer-footer span { color: #7a8493; font-size: 11px; line-height: 1.4; }.composer button { padding: 10px 18px; border: 0; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }.composer button:disabled { cursor: not-allowed; opacity: .5; }.chat-error { margin: 0; padding: 11px 13px; border-radius: 8px; background: #fef2f2; color: #b42318; white-space: pre-line; }
@media (max-width: 600px) { .chat-heading, .composer-footer { align-items: stretch; flex-direction: column; }.ai-note { text-align: left; }.composer button { width: 100%; } }
</style>
