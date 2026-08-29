<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import ChatWindow from "./ChatWindow.vue";
import SessionHistory from "./SessionHistory.vue";
import { apiFetch } from "../utils/api.js";

const props = defineProps({
  visible: { type: Boolean, default: false },
  turns: { type: Array, required: true },
  isRunning: { type: Boolean, default: false },
  discussionId: { type: String, default: "" },
  sessionId: { type: String, default: "" },
  expectedTurnCount: { type: Number, default: 0 },
  models: { type: Array, default: () => [] },
  moderatorName: { type: String, default: "" },
});

const emit = defineEmits(["summary-retried"]);
const { t } = useI18n();

const showHistory = ref(false);
const historyData = ref(null);
const historyLoading = ref(false);
const historyError = ref("");
const showChat = ref(false);
const retryingSummaryKey = ref("");
const retrySummaryError = ref("");
const resultsPanel = ref(null);
const userNearBottom = ref(true);
let forceNextTurnReveal = false;

const moderatorFailed = computed(() =>
  props.turns.some((turn) => isSummaryTurn(turn) && turn.status === "failed"),
);

function isNearPageBottom() {
  return document.documentElement.scrollHeight - (window.scrollY + window.innerHeight) < 150;
}

function updateScrollPosition() {
  userNearBottom.value = isNearPageBottom();
}

async function revealLatestTurn(behavior = "smooth") {
  await nextTick();
  const cards = resultsPanel.value?.querySelectorAll(".turn");
  cards?.[cards.length - 1]?.scrollIntoView({ behavior, block: "nearest" });
}

watch(
  () => props.isRunning,
  (running, wasRunning) => {
    if (running && !wasRunning) forceNextTurnReveal = true;
  },
);

watch(
  () => {
    const last = props.turns.at(-1);
    return last ? `${last.client_key || ""}:${last.status}` : "";
  },
  async () => {
    if (!forceNextTurnReveal && !userNearBottom.value) return;
    forceNextTurnReveal = false;
    await revealLatestTurn("smooth");
  },
  { flush: "post" },
);

onMounted(() => {
  updateScrollPosition();
  window.addEventListener("scroll", updateScrollPosition, { passive: true });
});

onBeforeUnmount(() => window.removeEventListener("scroll", updateScrollPosition));

watch(
  () => props.discussionId,
  () => {
    showHistory.value = false;
    historyData.value = null;
    historyError.value = "";
    showChat.value = false;
  },
);

async function loadHistory() {
  historyError.value = "";
  if (historyData.value || !props.discussionId) return;

  historyLoading.value = true;
  try {
    const response = await apiFetch(`/api/session/${props.discussionId}`);
    if (!response.ok) {
      const text = await response.text();
      throw new Error(text || `${t("common.requestFailed")}: ${response.status}`);
    }
    historyData.value = await response.json();
  } catch (error) {
    historyError.value = error instanceof Error
      ? error.message
      : t("discussion.failedLoadHistory");
  } finally {
    historyLoading.value = false;
  }
}

async function viewHistory() {
  showHistory.value = true;
  showChat.value = false;
  await loadHistory();
}

async function openChat() {
  showChat.value = true;
  showHistory.value = false;
  await loadHistory();
}

function appendHistoryMessage(message) {
  historyData.value?.messages.push(message);
}

function isSummaryTurn(turn) {
  return Boolean(turn?.is_summary || (props.moderatorName && turn?.speaker === props.moderatorName));
}

function turnKey(turn, index) {
  return turn.client_key || `${turn.round_number}-${turn.speaker}-${index}`;
}

async function responseError(response) {
  const text = await response.text();
  try {
    const data = JSON.parse(text);
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    }
    return data.message || text;
  } catch {
    return text || `${t("common.requestFailed")}: ${response.status}`;
  }
}

async function retrySummary(turn, index) {
  if (!props.discussionId || retryingSummaryKey.value) return;
  retrySummaryError.value = "";
  retryingSummaryKey.value = turnKey(turn, index);
  try {
    const response = await apiFetch(`/api/roundtable/${props.discussionId}/summary/retry`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ round_number: turn.round_number }),
    });
    if (!response.ok) throw new Error(await responseError(response));
    const data = await response.json();
    emit("summary-retried", {
      ...data.turn,
      is_summary: true,
      client_key: turn.client_key,
    });
  } catch (error) {
    retrySummaryError.value = error instanceof Error
      ? error.message
      : t("discussion.failedRetrySummary");
  } finally {
    retryingSummaryKey.value = "";
  }
}

function statusLabel(status) {
  const labels = {
    pending: t("common.pending"),
    generating: t("common.thinking"),
    thinking: t("common.thinking"),
    completed: t("common.completed"),
    failed: t("common.failed"),
    timed_out: t("common.timedOut"),
  };
  return labels[status] || status;
}
</script>

<template>
  <section v-if="visible" ref="resultsPanel" class="panel results">
    <div class="results-heading">
      <div>
        <h2>{{ t("discussion.resultTitle") }}</h2>
        <p v-if="sessionId" class="discussion-id">{{ t("common.sessionId") }}: {{ sessionId }}</p>
        <p v-if="discussionId" class="discussion-id">{{ t("common.discussionId") }}: {{ discussionId }}</p>
      </div>
      <span v-if="isRunning" class="live-badge">{{ t("common.live") }}</span>
    </div>

    <div v-if="discussionId && !isRunning" class="history-actions">
      <button type="button" @click="viewHistory">{{ t("discussion.viewHistory") }}</button>
      <button type="button" class="continue-button" @click="openChat">{{ t("discussion.continueDiscussion") }}</button>
    </div>

    <p v-if="historyLoading" class="history-state">{{ t("discussion.loadingHistory") }}</p>
    <p v-if="historyError" class="history-error">{{ historyError }}</p>
    <p v-if="moderatorFailed" class="summary-warning">
      {{ t("discussion.moderatorFailedNotice") }}
    </p>
    <p v-if="retrySummaryError" class="history-error">{{ retrySummaryError }}</p>
    <SessionHistory v-if="showHistory && historyData" :session="historyData.session" :messages="historyData.messages" :models="models" />
    <ChatWindow v-if="showChat && historyData" :session-id="discussionId" :session="historyData.session" :messages="historyData.messages" :models="models" @message-added="appendHistoryMessage" />

    <article
      v-for="(turn, index) in turns"
      :key="turnKey(turn, index)"
      class="turn"
      :class="{
        'thinking-turn': ['pending', 'generating', 'thinking'].includes(turn.status),
        'summary-turn': isSummaryTurn(turn),
      }"
    >
      <div v-if="isSummaryTurn(turn)" class="turn-header summary-header">
        <strong>{{ t("discussion.summaryTitle", { round: turn.round_number }) }}</strong>
        <span>{{ t("discussion.moderator") }}: {{ turn.speaker }}<br />{{ statusLabel(turn.status) }}</span>
      </div>
      <div v-else class="turn-header"><strong>{{ turn.speaker }}</strong><span>{{ t("discussion.turnTitle", { round: turn.round_number }) }} · {{ statusLabel(turn.status) }}</span></div>
      <div v-if="['pending', 'generating', 'thinking'].includes(turn.status) && !turn.message?.content" class="thinking-content">
        <span class="spinner" />
        <span>{{ t("common.thinking") }}</span>
      </div>
      <p v-else-if="turn.message">{{ turn.message.content }}</p>
      <p v-if="turn.truncated || turn.message?.truncated" class="truncated-notice">{{ t("discussion.truncated") }}</p>
      <p v-else-if="turn.error" class="turn-error">{{ turn.error }}</p>
      <details v-if="turn.error_detail" class="technical-details">
        <summary>{{ t("common.details") }}</summary>
        <pre>{{ turn.error_detail }}</pre>
      </details>
      <button
        v-if="isSummaryTurn(turn) && turn.status === 'failed' && discussionId"
        type="button"
        class="retry-summary"
        :disabled="Boolean(retryingSummaryKey)"
        @click="retrySummary(turn, index)"
      >
        {{ retryingSummaryKey === turnKey(turn, index) ? t("discussion.retryingSummary") : t("discussion.retrySummary") }}
      </button>
    </article>

    <p v-if="!isRunning && turns.length > 0" class="completed-message">
      {{ t("discussion.completedCount", { received: turns.length, expected: expectedTurnCount }) }}
    </p>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.panel { max-width: 1200px; margin: 0 auto 24px; padding: 30px; background: #fff; border: 1px solid #dce1e8; border-radius: 16px; color: #172033; text-align: left; box-shadow: 0 8px 30px rgb(20 34 55 / 5%); }
.results { display: grid; gap: 16px; }.results-heading { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; }.results-heading h2 { margin: 0 0 6px; line-height: 1.25; }.results-heading h2 span { color: #667085; font-size: .8em; }.discussion-id { margin: 0; color: #667085; font-size: 13px; word-break: break-all; }.live-badge { padding: 6px 11px; border-radius: 999px; background: #dcfce7; color: #166534; font-size: 12px; font-weight: 750; }
.history-actions { display: flex; flex-wrap: wrap; gap: 10px; }.history-actions button { padding: 9px 14px; border: 1px solid #c7d3e5; border-radius: 9px; background: #fff; color: #1d4ed8; font: inherit; font-weight: 700; line-height: 1.25; cursor: pointer; }.history-actions button span { color: #667085; font-size: 12px; }.history-actions .continue-button { background: #f5f7fa; color: #475467; }.history-state, .history-error, .summary-warning { margin: 0; padding: 11px 13px; border-radius: 8px; font-size: 13px; line-height: 1.55; }.history-state { background: #eff6ff; color: #1e40af; }.history-error { background: #fef2f2; color: #b42318; white-space: pre-line; }.summary-warning { background: #fffbeb; color: #92400e; }
.spinner { width: 17px; height: 17px; flex: 0 0 auto; border: 2px solid #93c5fd; border-top-color: #2563eb; border-radius: 50%; animation: spin .8s linear infinite; }
.turn { padding: 18px; border: 1px solid #dce1e8; border-radius: 11px; background: #fafafa; }.turn-header { display: flex; justify-content: space-between; gap: 16px; margin-bottom: 12px; }.turn-header span { color: #667085; font-size: 13px; white-space: pre-line; text-align: right; }.turn p { margin: 0; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }.turn-error { color: #b42318; }.completed-message { color: #667085; font-size: 13px; text-align: center; line-height: 1.55; }
.thinking-turn { border-color: #bfdbfe; background: #f8fbff; color: #475467; }
.thinking-content { display: flex; align-items: center; gap: 10px; min-height: 30px; color: #1e40af; font-size: 14px; line-height: 1.4; }
.turn .truncated-notice { margin-top: 10px; color: #b45309; font-size: 13px; font-weight: 700; }
.technical-details { margin-top: 10px; color: #667085; font-size: 12px; }.technical-details summary { cursor: pointer; font-weight: 750; }.technical-details pre { margin: 8px 0 0; max-height: 180px; overflow: auto; padding: 10px; border-radius: 8px; background: #fff; color: #344054; white-space: pre-wrap; overflow-wrap: anywhere; }
.retry-summary { margin-top: 12px; padding: 8px 12px; border: 1px solid #c7b8ea; border-radius: 8px; background: #fff; color: #6941c6; font: inherit; font-size: 13px; font-weight: 750; cursor: pointer; }.retry-summary:disabled { cursor: not-allowed; opacity: .55; }
.summary-turn { border-color: #b9a7e8; background: #faf7ff; }
.summary-header strong { color: #6941c6; font-size: 17px; }.summary-header strong small { color: #7f6aa8; font-size: 12px; }
@keyframes spin { to { transform: rotate(360deg); } }
@media (max-width: 650px) { .panel { padding: 20px 16px; }.turn-header { flex-direction: column; gap: 6px; }.turn-header span { text-align: left; } }
</style>
