<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import ModelIcon from "./ModelIcon.vue";
import { activeThinkingSeatNumbersForChannel } from "../utils/werewolfThinking.js";
import { safeText } from "../utils/i18nSafe.js";

const SOFT_PHASES = [
  { value: "night", labelKey: "werewolf.night" },
  { value: "wolf_discussion", labelKey: "werewolf.wolfDiscussion" },
  { value: "seer", labelKey: "werewolf.seer" },
  { value: "witch", labelKey: "werewolf.witch" },
  { value: "guard", labelKey: "werewolf.guard" },
  { value: "hunter", labelKey: "werewolf.hunter" },
  { value: "day", labelKey: "werewolf.day" },
  { value: "discussion", labelKey: "werewolf.discussion" },
  { value: "voting", labelKey: "werewolf.voting" },
  { value: "last_word", labelKey: "werewolf.lastWord" },
  { value: "custom", labelKey: "werewolf.custom" },
];

const PUBLIC_TYPES = new Set([
  "SYSTEM",
  "PUBLIC_MESSAGE",
  "ANNOUNCEMENT",
  "SYSTEM_ANNOUNCEMENT",
  "GOD_MESSAGE",
  "PLAYER_SPEECH",
  "SHERIFF_SPEECH",
  "VOTE_RESULT",
  "LAST_WORD",
  "GAME_RESULT",
]);

const props = defineProps({
  state: { type: Object, default: null },
  godView: { type: Object, default: null },
  events: { type: Array, default: () => [] },
  conversation: { type: Array, default: () => [] },
  liveStatus: { type: String, default: "idle" },
  privateChat: { type: Object, default: null },
  privateChatLoading: { type: Boolean, default: false },
  thinkingSeats: { type: Array, default: () => [] },
  contextInspector: { type: Object, default: null },
});

const emit = defineEmits([
  "refresh-conversation",
  "live",
  "send-god-message",
  "open-private-chat",
  "open-wolf-chat",
  "open-role-chat",
  "send-private-message",
  "private-ai-reply",
  "close-private-chat",
  "generate-public-speech",
  "queue-next",
  "queue-start",
  "queue-skip",
  "queue-stop",
  "set-soft-phase",
  "start-v5-vote",
  "collect-v5-votes",
  "load-context-inspector",
  "mark-dead",
  "mark-alive",
  "record-wolf-kill",
  "record-seer-check",
  "record-witch-action",
  "record-guard-protect",
  "grant-sheriff-badge",
  "destroy-sheriff-badge",
  "confirm-game-end",
]);

const { t } = useI18n();

const activeChannel = ref("public");
const messageDraft = ref("");
const customStage = ref("");
const toolSeat = ref(1);
const selectedPrivateSeat = ref(1);
const wolfKillActor = ref(1);
const wolfKillTarget = ref(1);
const seerActor = ref(1);
const seerTarget = ref(1);
const witchActor = ref(1);
const witchTarget = ref(1);
const witchAction = ref("save");
const guardActor = ref(1);
const guardTarget = ref(1);
const voteVoters = ref([]);
const queueStartSeat = ref(1);
const queueDirection = ref("clockwise");
const showAdvancedTools = ref(false);
const inspectorSeat = ref(1);
const messagesRef = ref(null);
const shouldStickToBottom = ref(true);
const showNewMessages = ref(false);

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

const v5 = computed(() => props.state?.conversation_v5 || props.godView?.conversation_v5 || {});
const queue = computed(() => v5.value.temporary_queue || {});
const seats = computed(() => {
  const godSeats = asArray(props.godView?.seats);
  const list = godSeats.length
    ? godSeats
    : asArray(props.state?.alive_players).map((seatNumber) => ({
        seat_number: seatNumber,
        ai_model: "AI",
        provider: "ai",
        persona: "hidden",
        alive: true,
      }));
  return [...list].sort((a, b) => a.seat_number - b.seat_number);
});
const aliveSeats = computed(() => seats.value.filter((seat) => seatStatus(seat.seat_number) !== "dead"));
const aliveCount = computed(() => asArray(props.state?.alive_players).length || aliveSeats.value.length);
const totalPlayers = computed(() => {
  const alive = asArray(props.state?.alive_players).length;
  const dead = asArray(props.state?.dead_players).length;
  return Math.max(alive + dead, seats.value.length);
});
const currentSoftPhase = computed(() => v5.value.soft_phase || "night");
const activeBackendChannelId = computed(() => {
  if (activeChannel.value === "public") return "public";
  if (activeChannel.value === "wolf") return "wolves";
  if (activeChannel.value === "private") return props.privateChat?.channel_id || props.privateChat?.chat_type || `private:seat${selectedPrivateSeat.value}`;
  return activeChannel.value;
});
const thinkingSeatNumbers = computed(() => (
  activeThinkingSeatNumbersForChannel(
    asArray(props.events),
    activeChannel.value === "public" ? asArray(props.thinkingSeats) : [],
    activeBackendChannelId.value,
  )
));
const publicMessages = computed(() => (
  asArray(props.conversation)
    .filter((message) => PUBLIC_TYPES.has(message.message_type))
    .map((message) => ({
      ...message,
      display_id: message.id || `${message.message_type}-${message.timestamp}-${message.seat_number || "system"}`,
    }))
));
const generationFailureMessages = computed(() => (
  asArray(props.events)
    .filter((event) => event.event_type === "AI_GENERATION_FAILED")
    .filter((event) => event.payload?.channel_id === "public")
    .filter((event) => event.payload?.technical_only !== true)
    .map((event, index) => ({
      display_id: `generation-failed-${event.timestamp || index}-${event.payload?.seat_number || "unknown"}`,
      message_type: "GENERATION_FAILED",
      speaker: t("common.system"),
      seat_number: event.payload?.seat_number,
      content: safeText(event.payload?.message) || t("werewolf.aiGenerationFailed"),
      timestamp: event.timestamp,
    }))
));
const visibleMessages = computed(() => {
  if (activeChannel.value !== "public") {
    const messages = asArray(props.privateChat?.messages).map((message) => ({
      ...message,
      display_id: message.id,
      message_type: message.local_auto_status === "thinking" ? "THINKING" : "PRIVATE",
      seat_number: message.speaker_seat,
      timestamp: message.created_at,
    }));
    for (const seatNumber of thinkingSeatNumbers.value) {
      if (messages.some((message) => message.message_type === "THINKING" && message.seat_number === seatNumber)) continue;
      messages.push({
        display_id: `thinking-${activeBackendChannelId.value}-${seatNumber}`,
        message_type: "THINKING",
        speaker: `Seat ${seatNumber}`,
        seat_number: seatNumber,
        content: t("common.thinking"),
      });
    }
    return messages;
  }
  const messages = [...publicMessages.value, ...generationFailureMessages.value]
    .sort((a, b) => messageTime(a) - messageTime(b));
  for (const seatNumber of thinkingSeatNumbers.value) {
    messages.push({
      display_id: `thinking-${seatNumber}`,
      message_type: "THINKING",
      speaker: `Seat ${seatNumber}`,
      seat_number: seatNumber,
      content: t("common.thinking"),
    });
  }
  return messages;
});
const channels = computed(() => [
  { id: "public", label: t("werewolf.publicHall"), hint: t("werewolf.everyoneSees") },
  { id: "wolf", label: t("werewolf.wolfChat"), hint: t("werewolf.godAndWolves") },
  { id: "seer", label: t("werewolf.seer"), hint: t("werewolf.private") },
  { id: "witch", label: t("werewolf.witch"), hint: t("werewolf.private") },
  { id: "guard", label: t("werewolf.guard"), hint: t("werewolf.private") },
  { id: "private", label: t("werewolf.privateChat"), hint: t("werewolf.godAndSeat") },
]);
const channelMembers = computed(() => {
  if (activeChannel.value === "public") {
    return ["God", ...seats.value.map((seat) => `Seat ${seat.seat_number}`)];
  }
  const participants = asArray(props.privateChat?.participants).length
    ? asArray(props.privateChat.participants)
    : [];
  return ["God", ...participants.map((seat) => `Seat ${seat}`)];
});
const voteCounts = computed(() => (
  v5.value?.vote_counts && typeof v5.value.vote_counts === "object" && !Array.isArray(v5.value.vote_counts)
    ? v5.value.vote_counts
    : {}
));
const sheriff = computed(() => props.state?.sheriff || props.godView?.sheriff || {});
const sheriffSeat = computed(() => Number(sheriff.value?.sheriff_seat || 0));
const badgeDestroyed = computed(() => Boolean(sheriff.value?.badge_destroyed));
const technicalGenerationFailures = computed(() => (
  asArray(props.events)
    .filter((event) => event.event_type === "AI_GENERATION_FAILED")
    .filter((event) => event.payload?.technical_only === true)
    .slice(-3)
));
const contextInspectorSources = computed(() => (
  props.contextInspector?.visible_sources && typeof props.contextInspector.visible_sources === "object"
    ? props.contextInspector.visible_sources
    : {}
));

watch(
  () => visibleMessages.value.length,
  async (nextLength, previousLength) => {
    await nextTick();
    if (shouldStickToBottom.value || previousLength === 0) {
      scrollMessagesToBottom();
    } else if (nextLength > previousLength) {
      showNewMessages.value = true;
    }
  },
);

function seatRole(seatNumber) {
  return props.godView?.roles?.[seatNumber] || "hidden";
}

function roleLabel(roleId) {
  const key = {
    hidden: "werewolf.hidden",
    werewolf: "werewolf.werewolf",
    wolf: "werewolf.werewolf",
    seer: "werewolf.seer",
    witch: "werewolf.witch",
    guard: "werewolf.guard",
    hunter: "werewolf.hunter",
    villager: "werewolf.villager",
  }[String(roleId || "").toLowerCase()];
  return key ? t(key) : roleId || t("werewolf.hidden");
}

function seatModel(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return formatModelName(seat?.ai_model || seat?.provider || "AI");
}

function seatModelId(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return String(seat?.ai_model || seat?.provider || "").toLowerCase();
}

function seatStatus(seatNumber) {
  if (asArray(props.state?.dead_players).includes(seatNumber)) return "dead";
  if (asArray(props.state?.alive_players).includes(seatNumber)) return "alive";
  return seats.value.find((seat) => seat.seat_number === seatNumber)?.alive === false ? "dead" : "unknown";
}

function isSheriff(seatNumber) {
  return !badgeDestroyed.value && sheriffSeat.value === Number(seatNumber);
}

function sheriffBadgeActionLabel() {
  if (isSheriff(toolSeat.value)) return t("werewolf.destroyBadge");
  if (sheriffSeat.value && !badgeDestroyed.value) return t("werewolf.transferBadge");
  return t("werewolf.giveBadge");
}

function handleSheriffBadgeAction() {
  if (isSheriff(toolSeat.value)) {
    emit("destroy-sheriff-badge");
    return;
  }
  emit("grant-sheriff-badge", { seat: toolSeat.value });
}

function formatVoteCount(count) {
  const numeric = Number(count);
  if (!Number.isFinite(numeric)) return safeText(count);
  return Number.isInteger(numeric) ? String(numeric) : String(numeric).replace(/\.0$/, "");
}

function formatModelName(model) {
  const names = {
    deepseek: "DeepSeek",
    kimi: "Kimi",
    moonshot: "Kimi",
    qwen: "Qwen",
    doubao: "Doubao",
    openai: "ChatGPT",
    gemini: "Gemini",
    claude: "Claude",
    glm: "GLM-5",
    minimax: "MiniMax",
  };
  return names[String(model || "").toLowerCase()] || safeText(model) || "AI";
}

function channelTitle() {
  if (activeChannel.value === "private") {
    return t("werewolf.privateChatWithSeat", { seat: selectedPrivateSeat.value });
  }
  return channels.value.find((channel) => channel.id === activeChannel.value)?.label || t("werewolf.channel");
}

function messageTitle(message) {
  if (message.message_type === "PLAYER_SPEECH" || message.message_type === "THINKING") {
    return `Seat ${message.seat_number} · ${seatModel(message.seat_number)}`;
  }
  if (message.message_type === "GENERATION_FAILED") return t("werewolf.seatFailed", { seat: message.seat_number || "" });
  if (message.message_type === "GOD_MESSAGE") return t("common.god");
  if (message.message_type === "PRIVATE") return safeText(message.speaker) || t("werewolf.private");
  if (message.message_type === "VOTE_RESULT") return t("werewolf.voteCount");
  if (message.message_type === "LAST_WORD") return t("werewolf.seatLastWord", { seat: message.seat_number || "" });
  if (message.message_type === "GAME_RESULT") return t("werewolf.gameResult");
  return safeText(message.speaker) || t("common.system");
}

function messageTime(message) {
  const timestamp = Date.parse(message?.timestamp || "");
  return Number.isFinite(timestamp) ? timestamp : 0;
}

function selectChannel(channelId) {
  activeChannel.value = channelId;
  messageDraft.value = "";
  if (channelId === "public") {
    emit("close-private-chat");
  } else if (channelId === "wolf") {
    emit("open-wolf-chat");
  } else if (channelId === "private") {
    emit("open-private-chat", { seatNumber: selectedPrivateSeat.value });
  } else {
    emit("open-role-chat", channelId);
  }
}

function onPrivateSeatChange() {
  if (activeChannel.value === "private") {
    emit("open-private-chat", { seatNumber: selectedPrivateSeat.value });
  }
}

function submitMessage() {
  const content = messageDraft.value.trim();
  if (!content) return;
  if (activeChannel.value === "public") {
    emit("send-god-message", content);
  } else if (props.privateChat?.id) {
    emit("send-private-message", { chatId: props.privateChat.id, content });
  }
  messageDraft.value = "";
}

function requestAiReply() {
  if (activeChannel.value === "public") {
    emit("generate-public-speech", toolSeat.value);
  } else if (props.privateChat?.id) {
    emit("private-ai-reply", { chatId: props.privateChat.id, seat: toolSeat.value });
  }
}

function toggleVoteVoter(seatNumber) {
  voteVoters.value = voteVoters.value.includes(seatNumber)
    ? voteVoters.value.filter((seat) => seat !== seatNumber)
    : [...voteVoters.value, seatNumber].sort((a, b) => a - b);
}

function selectedVoteVoters() {
  return voteVoters.value.length ? voteVoters.value : aliveSeats.value.map((seat) => seat.seat_number);
}

function quickMention(seatNumber) {
  activeChannel.value = "public";
  messageDraft.value = `@Seat${seatNumber} `;
}

function onSoftPhaseChange(event) {
  emit("set-soft-phase", { phase: event.target.value, customStage: customStage.value });
}

function applyCustomStage() {
  emit("set-soft-phase", { phase: "custom", customStage: customStage.value || "Custom" });
}

function onMessagesScroll() {
  const element = messagesRef.value;
  if (!element) return;
  const distanceFromBottom = element.scrollHeight - element.scrollTop - element.clientHeight;
  shouldStickToBottom.value = distanceFromBottom < 150;
  if (shouldStickToBottom.value) showNewMessages.value = false;
}

function scrollMessagesToBottom() {
  const element = messagesRef.value;
  if (!element) return;
  element.scrollTo({ top: element.scrollHeight, behavior: "smooth" });
  showNewMessages.value = false;
}
</script>

<template>
  <section class="game-room">
    <header class="hero">
      <div>
        <span class="eyebrow">{{ t("werewolf.conversationHostedMode") }}</span>
        <h2>{{ t("werewolf.publicHallTitle") }}</h2>
        <p>{{ t("werewolf.publicHallSubtitle") }}</p>
      </div>
      <div class="hero-pills">
        <span>{{ t("werewolf.alive") }} {{ aliveCount }}/{{ totalPlayers }}</span>
        <span>{{ safeText(v5.soft_phase_label) || t("werewolf.night") }}</span>
        <span>{{ safeText(liveStatus) }}</span>
      </div>
    </header>

    <section class="room-grid">
      <aside class="left-panel">
        <section class="panel-block">
          <h3>{{ t("werewolf.channels") }}</h3>
          <button
            v-for="channel in channels"
            :key="channel.id"
            type="button"
            class="channel-button"
            :class="{ active: activeChannel === channel.id }"
            @click="selectChannel(channel.id)"
          >
            <strong>{{ channel.label }}</strong>
            <small>{{ channel.hint }}</small>
            <i
              v-if="channel.id !== 'public' && (
                privateChat?.chat_type === channel.id
                || (channel.id === 'private' && (privateChat?.chat_type === `private:seat${selectedPrivateSeat}` || privateChat?.chat_type === 'god_seat'))
              )"
            >●</i>
          </button>
          <label v-if="activeChannel === 'private'" class="compact-label">
            {{ t("werewolf.privateSeat") }}
            <select v-model.number="selectedPrivateSeat" @change="onPrivateSeatChange">
              <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">
                {{ t("werewolf.seatNumber", { seat: seat.seat_number }) }} · {{ seatModel(seat.seat_number) }}
              </option>
            </select>
          </label>
        </section>

        <section class="panel-block">
          <h3>{{ t("werewolf.seats") }}</h3>
          <article
            v-for="seat in seats"
            :key="seat.seat_number"
            class="seat-card"
            :class="seatStatus(seat.seat_number)"
          >
            <ModelIcon :model-id="seatModelId(seat.seat_number)" :name="seatModel(seat.seat_number)" :size="36" />
            <div>
              <strong>
                S{{ seat.seat_number }} · {{ seatModel(seat.seat_number) }}
                <span v-if="isSheriff(seat.seat_number)" class="sheriff-badge" :title="t('werewolf.sheriffBadge')">
                  {{ t("werewolf.sheriffBadgeShort") }}
                </span>
              </strong>
              <span>{{ seatStatus(seat.seat_number) === "dead" ? t("werewolf.dead") : t("werewolf.alive") }}</span>
              <small>{{ t("werewolf.role") }}: {{ roleLabel(seatRole(seat.seat_number)) }}</small>
            </div>
            <button type="button" @click="quickMention(seat.seat_number)">@</button>
          </article>
        </section>
      </aside>

      <main class="chat-panel">
        <header class="chat-header">
          <div>
            <h3>{{ channelTitle() }}</h3>
            <p v-if="activeChannel === 'public'">
              {{ t("werewolf.publicInfoNote") }}
            </p>
            <p v-else>
              {{ t("werewolf.privateInfoNote") }}
            </p>
            <small class="channel-members">
              {{ t("werewolf.channelMembers") }}:
              {{ channelMembers.join(" · ") }}
            </small>
          </div>
          <button type="button" class="ghost small" @click="$emit('refresh-conversation')">{{ t("common.refresh") }}</button>
        </header>

        <div ref="messagesRef" class="messages" @scroll="onMessagesScroll">
          <article
            v-for="message in visibleMessages"
            :key="message.display_id"
            class="message"
            :class="message.message_type"
          >
            <div class="message-avatar">
              <ModelIcon
                v-if="message.message_type === 'PLAYER_SPEECH' || message.message_type === 'THINKING'"
                :model-id="seatModelId(message.seat_number)"
                :name="seatModel(message.seat_number)"
                :size="42"
              />
              <span v-else>{{ message.message_type === "GOD_MESSAGE" ? "G" : "#" }}</span>
            </div>
            <div class="message-body">
              <strong>{{ messageTitle(message) }}</strong>
              <p>{{ safeText(message.content) }}</p>
              <span v-if="message.message_type === 'THINKING'" class="spinner" />
            </div>
          </article>
          <p v-if="!visibleMessages.length" class="empty-chat">{{ t("werewolf.noMessages") }}</p>
        </div>

        <button v-if="showNewMessages" type="button" class="new-messages" @click="scrollMessagesToBottom">
          {{ t("werewolf.newMessages") }}
        </button>

        <form class="message-input" @submit.prevent="submitMessage">
          <input
            v-model="messageDraft"
            type="text"
            :placeholder="activeChannel === 'public' ? t('werewolf.godMessagePlaceholder', { at: '@' }) : t('werewolf.godPrivatePlaceholder')"
          />
          <button type="submit">{{ t("common.send") }}</button>
        </form>
      </main>

      <aside class="god-panel">
        <section class="assistant-card">
          <span class="eyebrow">{{ t("werewolf.godAssistant") }}</span>
          <h3>{{ safeText(v5.soft_phase_label) || t("werewolf.night") }}</h3>
          <p>{{ safeText(v5.suggested_next_step) || t("werewolf.defaultSuggestedNextStep") }}</p>
        </section>

        <section v-if="queue.active" class="assistant-card queue-card">
          <h3>{{ t("werewolf.temporaryQueue") }}</h3>
          <p>
            {{ t("werewolf.currentSpeaker", { seat: queue.current || "-" }) }}
            <br />
            {{ t("werewolf.nextSpeaker", { seat: queue.next || "-" }) }}
            <br />
            {{ t("werewolf.queueProgress", { current: (queue.current_index || 0) + 1, total: queue.order?.length || 0 }) }}
          </p>
          <div class="tool-grid">
            <button type="button" @click="$emit('queue-next')">{{ t("werewolf.nextSpeakerButton") }}</button>
            <button type="button" class="secondary" @click="$emit('queue-skip')">{{ t("werewolf.skip") }}</button>
            <button type="button" class="secondary" @click="$emit('queue-stop')">{{ t("werewolf.stop") }}</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>{{ t("werewolf.autoSpeaking") }}</h3>
          <label class="compact-label">
            {{ t("werewolf.startSeat") }}
            <select v-model.number="queueStartSeat">
              <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">
                {{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}
              </option>
            </select>
          </label>
          <label class="compact-label">
            {{ t("werewolf.direction") }}
            <select v-model="queueDirection">
              <option value="clockwise">{{ t("werewolf.clockwise") }}</option>
              <option value="counter_clockwise">{{ t("werewolf.counterClockwise") }}</option>
            </select>
          </label>
          <div class="tool-grid">
            <button type="button" class="secondary" @click="$emit('queue-start', { startSeat: queueStartSeat, direction: queueDirection })">
              {{ t("werewolf.startAutoSpeaking") }}
            </button>
            <button type="button" class="secondary" @click="$emit('queue-stop')">{{ t("werewolf.stop") }}</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>{{ t("werewolf.currentStage") }}</h3>
          <select :value="currentSoftPhase" @change="onSoftPhaseChange">
            <option v-for="phase in SOFT_PHASES" :key="phase.value" :value="phase.value">{{ t(phase.labelKey) }}</option>
          </select>
          <div class="inline-row">
            <input v-model="customStage" type="text" :placeholder="t('werewolf.customStage')" />
            <button type="button" class="secondary" @click="applyCustomStage">{{ t("werewolf.set") }}</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>{{ t("werewolf.godTools") }}</h3>
          <label class="compact-label">
            {{ t("werewolf.selectedSeat") }}
            <select v-model.number="toolSeat">
              <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">
                {{ t("werewolf.seatNumber", { seat: seat.seat_number }) }} · {{ seatModel(seat.seat_number) }}
              </option>
            </select>
          </label>
          <div class="tool-grid">
            <button type="button" class="secondary" @click="requestAiReply">{{ t("werewolf.manualGenerateReply") }}</button>
            <button type="button" class="secondary" @click="$emit('mark-dead', { seat: toolSeat })">{{ t("werewolf.markDead") }}</button>
            <button type="button" class="secondary" @click="$emit('mark-alive', { seat: toolSeat })">{{ t("werewolf.markAlive") }}</button>
            <button type="button" class="secondary" @click="handleSheriffBadgeAction">{{ sheriffBadgeActionLabel() }}</button>
          </div>
          <p class="debug-hint">{{ t("werewolf.manualGenerateHint") }}</p>
        </section>

        <section class="assistant-card">
          <h3>{{ t("werewolf.voting") }}</h3>
          <p>{{ t("werewolf.votingHint") }}</p>
          <div class="seat-checks">
            <label v-for="seat in aliveSeats" :key="seat.seat_number">
              <input
                type="checkbox"
                :checked="voteVoters.includes(seat.seat_number)"
                @change="toggleVoteVoter(seat.seat_number)"
              />
              {{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}
            </label>
          </div>
          <div class="tool-grid">
            <button type="button" class="secondary" @click="$emit('start-v5-vote', { voters: selectedVoteVoters() })">{{ t("werewolf.startVote") }}</button>
            <button type="button" class="secondary" @click="$emit('collect-v5-votes', { voters: selectedVoteVoters() })">{{ t("werewolf.startAiVote") }}</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>{{ t("werewolf.quickRecords") }}</h3>
          <label class="compact-label">
            {{ t("werewolf.wolfActor") }}
            <select v-model.number="wolfKillActor">
              <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
            </select>
          </label>
          <label class="compact-label">
            {{ t("werewolf.killTarget") }}
            <select v-model.number="wolfKillTarget">
              <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
            </select>
          </label>
          <button type="button" class="secondary" @click="$emit('record-wolf-kill', { actorSeat: wolfKillActor, target: wolfKillTarget })">{{ t("werewolf.recordWolfKill") }}</button>

          <details>
            <summary>{{ t("werewolf.specialRoleRecords") }}</summary>
            <label class="compact-label">
              {{ t("werewolf.seerActor") }}
              <select v-model.number="seerActor">
                <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <label class="compact-label">
              {{ t("werewolf.checkTarget") }}
              <select v-model.number="seerTarget">
                <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <button type="button" class="secondary" @click="$emit('record-seer-check', { actorSeat: seerActor, target: seerTarget })">{{ t("werewolf.recordSeerCheck") }}</button>

            <label class="compact-label">
              {{ t("werewolf.witchActor") }}
              <select v-model.number="witchActor">
                <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <label class="compact-label">
              {{ t("werewolf.witchTarget") }}
              <select v-model.number="witchTarget">
                <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <div class="inline-row">
              <select v-model="witchAction">
                <option value="save">{{ t("werewolf.save") }}</option>
                <option value="poison">{{ t("werewolf.poison") }}</option>
                <option value="skip">{{ t("werewolf.skip") }}</option>
              </select>
              <button type="button" class="secondary" @click="$emit('record-witch-action', { actorSeat: witchActor, actionType: witchAction, target: witchTarget })">
                {{ t("werewolf.recordWitch") }}
              </button>
            </div>

            <label class="compact-label">
              {{ t("werewolf.guardActor") }}
              <select v-model.number="guardActor">
                <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <label class="compact-label">
              {{ t("werewolf.protectedPlayer") }}
              <select v-model.number="guardTarget">
                <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <button type="button" class="secondary" @click="$emit('record-guard-protect', { actorSeat: guardActor, target: guardTarget })">
              {{ t("werewolf.recordGuardProtect") }}
            </button>
          </details>
        </section>

        <section class="assistant-card">
          <button type="button" class="ghost" @click="showAdvancedTools = !showAdvancedTools">
            {{ t("werewolf.advanced") }} {{ showAdvancedTools ? "▲" : "▼" }}
          </button>
          <div v-if="showAdvancedTools" class="advanced-stack">
            <label class="compact-label">
              {{ t("werewolf.contextInspectorSeat") }}
              <select v-model.number="inspectorSeat">
                <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">{{ t("werewolf.seatNumber", { seat: seat.seat_number }) }}</option>
              </select>
            </label>
            <button type="button" class="secondary" @click="$emit('load-context-inspector', { seat: inspectorSeat })">
              {{ t("werewolf.inspectContext") }}
            </button>
            <div v-if="contextInspector" class="inspector-box">
              <strong>
                {{ t("werewolf.seatNumber", { seat: contextInspector?.seat_number || "-" }) }} · {{ roleLabel(contextInspector?.role) }}
                <br />
                {{ contextInspector?.alive ? t("werewolf.alive") : t("werewolf.dead") }}
              </strong>
              <p v-for="(source, name) in contextInspectorSources" :key="name">
                {{ name }}:
                {{ source?.visible ? t("common.yes") : t("common.no") }}
                · {{ t("werewolf.messageCount", { count: source?.count || 0 }) }}
              </p>
            </div>
          </div>
        </section>

        <section class="assistant-card">
          <h3>{{ t("werewolf.voteCount") }}</h3>
          <small v-if="v5.active_vote_session_id" class="debug-hint">
            {{ t("werewolf.voteSession") }}: {{ safeText(v5.active_vote_session_id).slice(0, 8) }}
          </small>
          <p v-if="Object.keys(voteCounts).length">
            <span v-for="(count, target) in voteCounts" :key="target">{{ t("werewolf.voteCountLine", { seat: target, count: formatVoteCount(count) }) }}<br /></span>
          </p>
          <p v-else>{{ t("werewolf.noVotes") }}</p>
        </section>

        <section v-if="technicalGenerationFailures.length" class="assistant-card warning">
          <h3>{{ t("werewolf.technicalFailures") }}</h3>
          <p v-for="event in technicalGenerationFailures" :key="event.payload?.turn_id || event.timestamp">
            {{ safeText(event.payload?.message) }}
          </p>
        </section>

        <section v-if="v5.possible_winner" class="assistant-card warning">
          <h3>{{ t("werewolf.possibleGameEnd") }}</h3>
          <p>{{ t("werewolf.possibleWinner", { winner: v5.possible_winner }) }}</p>
          <button type="button" @click="$emit('confirm-game-end', { winningTeam: v5.possible_winner })">
            {{ t("werewolf.confirmGameEnd") }}
          </button>
        </section>

        <button type="button" class="ghost" @click="$emit('live')">{{ t("werewolf.liveEvents") }}</button>
      </aside>
    </section>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.game-room { display: grid; gap: 16px; color: #152033; }
.hero, .left-panel, .chat-panel, .god-panel, .assistant-card {
  min-width: 0;
  border: 1px solid #dce3ed;
  border-radius: 18px;
  background: #fff;
  box-shadow: 0 14px 30px rgba(15, 23, 42, .06);
}
.hero { display: flex; justify-content: space-between; gap: 18px; padding: 20px; align-items: center; }
.hero h2, h3, p { margin: 0; }
.hero h2 { font-size: 26px; color: #172033; line-height: 1.25; }
.hero h2 span, .hero p { color: #667085; }
.hero p { margin-top: 6px; line-height: 1.55; }
.eyebrow { display: block; margin-bottom: 5px; color: #7c3aed; font-size: 12px; font-weight: 850; letter-spacing: .04em; text-transform: uppercase; }
.hero-pills { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.hero-pills span { padding: 8px 10px; border-radius: 999px; background: #f4f0ff; color: #5b21b6; font-size: 12px; font-weight: 800; }
.room-grid { display: grid; grid-template-columns: 250px minmax(0, 1fr) 310px; gap: 16px; align-items: start; }
.left-panel, .god-panel { display: grid; gap: 14px; padding: 14px; }
.panel-block { display: grid; gap: 9px; }
.channel-button, .seat-card {
  width: 100%;
  min-width: 0;
  display: grid;
  gap: 3px;
  padding: 10px;
  border: 1px solid #e1e7f0;
  border-radius: 14px;
  background: #fbfcfe;
  color: #172033;
  text-align: left;
}
.channel-button { position: relative; cursor: pointer; }
.channel-button.active { border-color: #8b5cf6; background: #f7f3ff; }
.channel-button small, .seat-card span, .seat-card small, .chat-header p, .chat-header .channel-members, .assistant-card p, label { color: #667085; font-size: 12px; line-height: 1.45; }
.channel-button i { position: absolute; right: 10px; top: 10px; color: #7c3aed; font-style: normal; }
.seat-card { grid-template-columns: 38px minmax(0, 1fr) auto; align-items: center; }
.seat-card.dead { opacity: .56; background: #f4f4f5; }
.seat-card button { min-height: 30px; padding: 4px 8px; border-radius: 999px; }
.sheriff-badge { display: inline-flex; margin-left: 5px; padding: 2px 6px; border-radius: 999px; background: #fef3c7; color: #92400e; font-size: 11px; vertical-align: middle; }
.chat-panel { min-height: 720px; display: grid; grid-template-rows: auto minmax(0, 1fr) auto; gap: 12px; padding: 16px; }
.chat-header { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.messages { display: grid; align-content: start; gap: 12px; max-height: 660px; overflow-y: auto; padding-right: 4px; }
.message { display: grid; grid-template-columns: 42px minmax(0, 1fr); gap: 12px; padding: 13px; border: 1px solid #e1e7f0; border-radius: 16px; background: #f8fafc; }
.message.PLAYER_SPEECH { background: #eef4ff; }
.message.THINKING { background: #f8fafc; border-style: dashed; }
.message.GENERATION_FAILED { background: #fff7ed; border-color: #fed7aa; }
.message.GOD_MESSAGE { background: #f4f0ff; }
.message.PRIVATE { background: #fff7ed; }
.message-avatar { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 999px; background: #edf3ff; color: #1d4ed8; font-weight: 850; }
.message-body { min-width: 0; }
.message-body p { margin-top: 6px; color: #344054; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.channel-members { display: block; margin-top: 6px; overflow-wrap: anywhere; }
.debug-hint { color: #8a94a6; font-size: 11px; }
.spinner { display: inline-block; width: 16px; height: 16px; margin-top: 8px; border: 2px solid #c7d2fe; border-top-color: #4f46e5; border-radius: 999px; animation: spin .8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.empty-chat { padding: 18px; border: 1px dashed #d0d5dd; border-radius: 14px; color: #667085; text-align: center; }
.new-messages { justify-self: center; min-height: 34px; margin-top: -4px; padding: 6px 12px; border: 1px solid #bfdbfe; border-radius: 999px; background: #eff6ff; color: #1d4ed8; }
.message-input, .inline-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
.assistant-card { display: grid; gap: 10px; padding: 13px; box-shadow: none; }
.assistant-card.warning { border-color: #fdba74; background: #fff7ed; }
.tool-grid { display: grid; gap: 8px; }
.compact-label, .advanced-stack { display: grid; gap: 6px; }
.seat-checks { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.seat-checks label { display: flex; gap: 6px; align-items: center; padding: 7px 8px; border: 1px solid #e1e7f0; border-radius: 10px; background: #fbfcfe; }
.seat-checks input { min-height: 0; width: auto; }
.inspector-box { display: grid; gap: 6px; padding: 10px; border: 1px solid #e1e7f0; border-radius: 12px; background: #f8fafc; }
.inspector-box p { font-size: 12px; color: #475467; }
details { display: grid; gap: 9px; padding: 10px; border: 1px solid #e1e7f0; border-radius: 12px; background: #fbfcfe; }
details[open] { display: grid; }
summary { cursor: pointer; font-weight: 850; color: #5b21b6; }
input, select { min-width: 0; min-height: 40px; padding: 9px 10px; border: 1px solid #d0d5dd; border-radius: 11px; font: inherit; }
button { min-height: 40px; padding: 9px 12px; border: 1px solid #7c3aed; border-radius: 11px; background: #7c3aed; color: #fff; font: inherit; font-weight: 800; cursor: pointer; }
.secondary, .ghost { background: #fff; color: #5b21b6; }
.ghost { border-color: #d8b4fe; }
.small { min-height: 32px; padding: 6px 9px; font-size: 12px; }
@media (max-width: 1120px) { .room-grid { grid-template-columns: 230px minmax(0, 1fr); } .god-panel { grid-column: 1 / -1; } }
@media (max-width: 760px) { .hero, .chat-header { display: grid; } .hero-pills { justify-content: flex-start; } .room-grid { grid-template-columns: minmax(0, 1fr); } .message-input, .inline-row { grid-template-columns: minmax(0, 1fr); } }
</style>
