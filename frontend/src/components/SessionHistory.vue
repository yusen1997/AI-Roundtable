<script setup>
import { useI18n } from "vue-i18n";
import ModelIcon from "./ModelIcon.vue";

const props = defineProps({
  session: { type: Object, required: true },
  messages: { type: Array, required: true },
  models: { type: Array, default: () => [] },
  groupChat: { type: Boolean, default: false },
});
const { t } = useI18n();

function modeLabel(mode) {
  const labels = {
    structured: t("mode.structured"),
    open_chat: t("mode.openConversation"),
    simulation: t("mode.simulation"),
  };
  return labels[mode] || mode;
}

function participantName(participant) {
  return participant.model || participant.name || "AI";
}

function modelById(modelId) {
  const normalized = String(modelId || "").toLowerCase();
  return props.models.find((model) => (
    model.id === normalized || model.name?.toLowerCase() === normalized
  ));
}

function modelBySpeaker(speaker) {
  const normalized = String(speaker || "").toLowerCase();
  return props.models.find((model) => (
    model.id === normalized || model.name?.toLowerCase() === normalized
  ));
}

function requestedTemperature(participant) {
  return Number(participant.temperature ?? 0.7).toFixed(1);
}

function actualTemperature(participant) {
  const modelId = participant.model || participant.name || "";
  const capability = modelById(modelId)?.capabilities?.temperature;
  const actual = capability?.mode === "fixed"
    ? capability.value
    : participant.temperature ?? capability?.default ?? 0.7;
  return Number(actual).toFixed(1);
}

function timestampLabel(timestamp) {
  if (!timestamp) return "";
  return new Intl.DateTimeFormat(undefined, {
    hour: "2-digit", minute: "2-digit",
  }).format(new Date(timestamp));
}
</script>

<template>
  <section class="history-panel">
    <header>
      <div>
        <span class="eyebrow">{{ t("history.title") }}</span>
        <h3>{{ session.title }}</h3>
      </div>
      <span class="mode-badge">{{ modeLabel(session.mode) }}</span>
    </header>

    <div class="participants">
      <strong>{{ t("history.participants") }}</strong>
      <div class="participant-list">
        <span v-for="(participant, index) in session.participants" :key="`${participantName(participant)}-${index}`">
          <ModelIcon :model="modelById(participantName(participant))" :model-id="participantName(participant)" :size="24" />
          {{ modelById(participantName(participant))?.name || participantName(participant) }}
          <small>
            {{ t("chat.requestedT") }} {{ requestedTemperature(participant) }}
            · {{ t("chat.actualT") }} {{ actualTemperature(participant) }}
          </small>
        </span>
      </div>
    </div>

    <div class="message-list" :class="{ 'group-chat-list': groupChat }">
      <article v-for="(message, index) in messages" :key="`${message.timestamp}-${index}`" class="history-message" :class="{ 'user-bubble': groupChat && message.role === 'user', 'ai-bubble': groupChat && message.role !== 'user' }">
        <div class="message-meta">
          <strong class="speaker-label">
            <ModelIcon
              v-if="message.speaker !== 'user'"
              :model="modelBySpeaker(message.speaker)"
              :name="message.speaker"
              :size="24"
            />
            {{ message.message_type === 'summary' ? `${message.speaker} · ${t("discussion.moderator")}` : message.speaker === 'user' ? t("chat.yourMessage") : message.speaker }}
          </strong>
          <span v-if="message.message_type === 'summary'">{{ t("discussion.summaryTitle", { round: message.round_number ?? "" }) }}</span>
          <span v-else-if="groupChat">{{ timestampLabel(message.timestamp) }}</span>
          <span v-else-if="session.mode === 'structured' && message.round_number !== null && message.round_number !== undefined">
            {{ t("discussion.turnTitle", { round: message.round_number }) }}
          </span>
          <span v-else-if="session.mode === 'open_chat'">{{ t("history.chatMessage") }}</span>
          <span v-else>{{ message.message_type || t("chat.message") }}</span>
        </div>
        <p>{{ message.content }}</p>
        <p v-if="message.truncated" class="truncated-notice">{{ t("discussion.truncated") }}</p>
      </article>
    </div>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.history-panel { display: grid; gap: 18px; padding: 20px; border: 1px solid #cfd9ea; border-radius: 13px; background: #f8faff; }
header { display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; }
.eyebrow { color: #2563eb; font-size: 11px; font-weight: 800; letter-spacing: .12em; }
h3 { margin: 7px 0 0; color: #172033; font-size: 20px; line-height: 1.4; }
.mode-badge { flex: 0 0 auto; padding: 6px 10px; border-radius: 999px; background: #e8efff; color: #244eac; font-size: 12px; font-weight: 700; }
.participants { display: grid; gap: 9px; padding-bottom: 16px; border-bottom: 1px solid #dce3ee; color: #344054; font-size: 13px; }
.participant-list { display: flex; flex-wrap: wrap; gap: 8px; }
.participant-list > span { display: flex; gap: 7px; align-items: center; padding: 6px 9px; border: 1px solid #d6dfed; border-radius: 8px; background: #fff; color: #344054; font-weight: 700; text-transform: capitalize; }
.participant-list small { color: #667085; font-weight: 500; }
.message-list { display: grid; gap: 11px; }
.history-message { padding: 15px; border: 1px solid #dde3ec; border-radius: 10px; background: #fff; }
.message-meta { display: flex; justify-content: space-between; gap: 16px; margin-bottom: 9px; color: #172033; }
.speaker-label { display: inline-flex; gap: 8px; align-items: center; }
.message-meta span { color: #667085; font-size: 12px; }
.history-message p { margin: 0; color: #344054; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.history-message .truncated-notice { margin-top: 8px; color: #b45309; font-size: 13px; font-weight: 700; }
.group-chat-list { gap: 15px; }.group-chat-list .history-message { width: min(78%, 720px); }.group-chat-list .user-bubble { justify-self: end; border-color: #b8cdf8; background: #eaf2ff; }.group-chat-list .ai-bubble { justify-self: start; background: #fff; }.group-chat-list .user-bubble .message-meta { flex-direction: row; }.group-chat-list .message-meta strong { color: #1d4ed8; }
@media (max-width: 600px) { header, .message-meta { flex-direction: column; }.mode-badge { align-self: flex-start; } }
</style>
