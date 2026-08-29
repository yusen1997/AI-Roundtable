<script setup>
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import DiscussionResult from "../components/DiscussionResult.vue";
import DiscussionSettings from "../components/DiscussionSettings.vue";
import ParticipantEditor from "../components/ParticipantEditor.vue";
import { apiFetch } from "../utils/api.js";
import {
  buildMissingModelMessage,
  createDefaultDiscussionParticipants,
} from "../utils/discussionParticipants.js";

const props = defineProps({
  models: { type: Array, default: () => [] },
  loadingModels: { type: Boolean, default: false },
});

const route = useRoute();
const router = useRouter();
const { t } = useI18n();
const topic = ref("");
const rounds = ref(2);
const discussionStyle = ref(route.query.style || "meeting");
const responseStyle = ref("normal");
const participants = ref(createDefaultDiscussionParticipants());
const turns = ref([]);
const isRunning = ref(false);
const errorMessage = ref("");
const discussionId = ref("");
const currentSessionId = ref("");
let nextTurnKey = 1;

const selectedParticipants = computed(() =>
  participants.value.filter((participant) => participant.modelId),
);
const expectedTurnCount = computed(
  () => selectedParticipants.value.length * Number(rounds.value || 0),
);
const shouldShowResults = computed(
  () => isRunning.value || turns.value.length > 0 || Boolean(discussionId.value),
);
const moderatorName = computed(() => {
  const moderator = selectedParticipants.value.find(
    (participant) => participant.personaType === "moderator",
  );
  return moderator ? modelById(moderator.modelId)?.name || moderator.modelId : "";
});

function modelById(modelId) {
  return props.models.find((model) => model.id === modelId);
}

function participantPayload(participant) {
  return {
    model: participant.modelId,
    temperature: Number(participant.temperature),
    persona_type: participant.personaType || "analyst",
    custom_instruction: participant.customInstruction?.trim() || null,
  };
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
  } else if (event.type === "discussion_completed" || event.type === "discussion_started") {
    discussionId.value = event.discussion_id || "";
    currentSessionId.value = event.discussion_id || "";
  } else if (event.round_number && event.speaker) {
    turns.value.push(event);
  }
}

function handleSummaryRetried(updatedTurn) {
  const index = turns.value.findIndex(
    (turn) => turn.round_number === updatedTurn.round_number
      && turn.speaker === updatedTurn.speaker
      && (turn.is_summary || turn.speaker === moderatorName.value),
  );
  if (index >= 0) {
    const stableKey = turns.value[index].client_key;
    turns.value.splice(index, 1, {
      ...updatedTurn,
      is_summary: true,
      client_key: updatedTurn.client_key || stableKey,
    });
  } else {
    turns.value.push({
      ...updatedTurn,
      is_summary: true,
      client_key: `stream-turn-${nextTurnKey++}`,
    });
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
  handleStreamEvent(JSON.parse(data));
}

async function getErrorMessage(response) {
  const responseText = await response.text();
  if (!responseText) return `${t("common.requestFailed")}: ${response.status}`;
  try {
    const data = JSON.parse(responseText);
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    return data.message || `${t("common.requestFailed")}: ${response.status}`;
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
    errorMessage.value = t("discussion.enterTopic");
    return;
  }
  if (!Number.isInteger(roundCount) || roundCount < 1 || roundCount > 10) {
    errorMessage.value = t("discussion.roundsInvalid");
    return;
  }
  const missingModelMessage = buildMissingModelMessage(participants.value, {
    assignModelToEverySeat: t("discussion.assignModelToEverySeat"),
    seatMissingModel: t("discussion.seatMissingModel"),
    moderatorSeatMissingModel: t("discussion.moderatorSeatMissingModel"),
  });
  if (missingModelMessage) {
    errorMessage.value = missingModelMessage;
    return;
  }
  if (selectedParticipants.value.length === 0) {
    errorMessage.value = t("discussion.addParticipant");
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
        participants: participants.value.map(participantPayload),
      }),
    });
    if (!response.ok) throw new Error(await getErrorMessage(response));
    if (!response.body) throw new Error(t("chat.streamingUnsupported"));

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
    errorMessage.value = error instanceof Error ? error.message : t("discussion.startFailed");
  } finally {
    isRunning.value = false;
  }
}
</script>

<template>
  <main class="page">
    <section class="panel">
      <nav class="breadcrumb">{{ t("discussion.breadcrumb") }}</nav>
      <header class="page-header">
        <button type="button" class="back-button" :disabled="isRunning" @click="router.push('/')">{{ t("discussion.backHome") }}</button>
        <div>
          <h1>{{ t("discussion.title") }}</h1>
          <p>{{ t("discussion.subtitle") }}</p>
        </div>
      </header>

      <div class="topic-field">
        <label for="topic">{{ t("discussion.topic") }}</label>
        <textarea id="topic" v-model="topic" :placeholder="t('discussion.topicPlaceholder')" :disabled="isRunning" />
      </div>

      <DiscussionSettings v-model:rounds="rounds" v-model:discussion-style="discussionStyle" v-model:response-style="responseStyle" :disabled="isRunning" />
      <ParticipantEditor v-model:participants="participants" :models="models" :disabled="isRunning" :loading="loadingModels" />

      <button class="start-button" :disabled="isRunning || loadingModels" @click="startDiscussion">
        {{ isRunning ? t("discussion.inProgress") : t("discussion.start") }}
      </button>
      <p v-if="errorMessage" class="error">{{ errorMessage }}</p>
    </section>

    <DiscussionResult
      :visible="shouldShowResults"
      :turns="turns"
      :is-running="isRunning"
      :session-id="currentSessionId"
      :discussion-id="discussionId"
      :expected-turn-count="expectedTurnCount"
      :models="models"
      :moderator-name="moderatorName"
      @summary-retried="handleSummaryRetried"
    />
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.page { min-height: 100vh; max-width: 100vw; padding: 36px 18px; background: #f3f5f8; color: #172033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.panel { width: min(1200px, 100%); max-width: 100%; min-width: 0; margin: 0 auto 24px; padding: 30px; background: #fff; border: 1px solid #dce1e8; border-radius: 16px; text-align: left; box-shadow: 0 8px 30px rgb(20 34 55 / 5%); }
.breadcrumb { margin-bottom: 14px; color: #667085; font-size: 13px; line-height: 1.45; }
.page-header { display: grid; gap: 22px; margin-bottom: 28px; }
.page-header h1 { margin: 0 0 9px; color: #101828; font-size: 34px; line-height: 1.08; }
.page-header h1 span { color: #3567cf; font-size: .68em; }
.page-header p { margin: 0; color: #667085; line-height: 1.6; }
.back-button { justify-self: start; padding: 8px 12px; border: 1px solid #d5dce7; border-radius: 9px; background: #fff; color: #475467; font: inherit; cursor: pointer; }
.topic-field { margin-bottom: 24px; }
.topic-field label { display: block; margin-bottom: 9px; font-weight: 750; line-height: 1.35; }
.topic-field label span { color: #667085; font-size: .88em; }
.topic-field textarea { width: 100%; min-height: 118px; padding: 12px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; line-height: 1.55; resize: vertical; }
.topic-field textarea:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
.start-button { margin-top: 24px; padding: 12px 20px; border: 0; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }
button:disabled { cursor: not-allowed; opacity: .5; }
.error { margin-top: 16px; color: #b42318; white-space: pre-line; }
</style>
