<script setup>
import { computed, nextTick, ref, watch } from "vue";

const PUBLIC_MESSAGE_TYPES = new Set([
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

const NIGHT_PHASES = new Set([
  "NIGHT",
  "night",
  "WOLF_DISCUSSION",
  "wolf_discussion",
  "WOLF_KILL",
  "wolf_kill",
  "WOLF_ACTION",
  "wolf_action",
  "SEER_ACTION",
  "seer_action",
  "WITCH_ACTION",
  "witch_action",
]);
const DAY_PHASES = new Set([
  "DAY",
  "DAY_ANNOUNCEMENT",
  "DISCUSSION",
  "discussion",
  "VOTING",
  "voting",
  "EXECUTE",
  "execute",
  "LAST_WORD",
  "last_word",
]);

const props = defineProps({
  state: { type: Object, default: null },
  godView: { type: Object, default: null },
  events: { type: Array, default: () => [] },
  conversation: { type: Array, default: () => [] },
  liveStatus: { type: String, default: "idle" },
  privateChat: { type: Object, default: null },
  privateChatLoading: { type: Boolean, default: false },
});

const emit = defineEmits([
  "god-start",
  "god-advance",
  "start-vote",
  "refresh-conversation",
  "live",
  "generate-speech",
  "generate-vote",
  "generate-night",
  "send-god-message",
  "open-private-chat",
  "open-wolf-chat",
  "send-private-message",
  "close-private-chat",
]);

const showGodView = ref(false);
const godMessage = ref("");
const privateMessage = ref("");
const messagesRef = ref(null);
const showNewMessages = ref(false);
const shouldStickToBottom = ref(true);

const seats = computed(() => {
  const godSeats = props.godView?.seats || [];
  if (godSeats.length) {
    return [...godSeats].sort((a, b) => a.seat_number - b.seat_number);
  }
  return (props.state?.alive_players || []).map((seatNumber) => ({
    seat_number: seatNumber,
    ai_model: "AI",
    provider: "ai",
    persona: "hidden",
    alive: true,
  }));
});

const turn = computed(() => props.state?.turn || props.godView?.turn || {});
const currentSeat = computed(() => turn.value.current_seat || thinkingSeatNumber.value);
const gamePhase = computed(() => props.state?.god_phase || props.godView?.god_phase || props.state?.phase || "-");
const phaseStatus = computed(() => (
  props.state?.phase_status || props.godView?.phase_status || null
));
const sheriffSeat = computed(() => props.state?.sheriff?.sheriff_seat || props.godView?.sheriff?.sheriff_seat || null);
const aliveCount = computed(() => props.state?.alive_players?.length || 0);
const totalPlayers = computed(() => {
  const alive = props.state?.alive_players?.length || 0;
  const dead = props.state?.dead_players?.length || 0;
  return Math.max(alive + dead, seats.value.length);
});

const publicMessages = computed(() => (
  (props.conversation || [])
    .filter((message) => PUBLIC_MESSAGE_TYPES.has(message.message_type))
    .map((message) => ({
      ...message,
      display_id: message.id || `${message.message_type}-${message.timestamp}-${message.seat_number || "system"}`,
    }))
));

const thinkingSeatNumber = computed(() => {
  if (turn.value.status === "THINKING" || turn.value.status === "GENERATING") {
    return turn.value.current_seat || null;
  }
  const latestThinking = [...props.events].reverse().find((event) => (
    event.event_type === "AI_THINKING" || event.event_type === "AI_GENERATING"
  ));
  const seatNumber = latestThinking?.payload?.seat_number || null;
  if (!seatNumber) return null;
  const latestSpeech = [...props.events].reverse().find((event) => (
    event.event_type === "PLAYER_SPEECH" && event.payload?.seat_number === seatNumber
  ));
  if (!latestSpeech) return seatNumber;
  const thinkingTime = Date.parse(latestThinking.timestamp || "");
  const speechTime = Date.parse(latestSpeech.timestamp || "");
  return Number.isFinite(thinkingTime) && Number.isFinite(speechTime) && thinkingTime > speechTime
    ? seatNumber
    : null;
});

const chatMessages = computed(() => {
  const messages = [...publicMessages.value];
  if (thinkingSeatNumber.value) {
    messages.push({
      display_id: `thinking-${thinkingSeatNumber.value}-${gamePhase.value}`,
      message_type: "THINKING",
      speaker: seatModel(thinkingSeatNumber.value),
      seat_number: thinkingSeatNumber.value,
      content: "Thinking...\n正在思考...",
    });
  }
  return messages;
});

watch(
  () => chatMessages.value.length,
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

function seatModel(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return formatModelName(seat?.ai_model || seat?.provider || "AI");
}

function seatStatus(seatNumber) {
  if (props.state?.dead_players?.includes(seatNumber)) return "dead";
  if (props.state?.alive_players?.includes(seatNumber)) return "alive";
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return seat?.alive === false ? "dead" : "unknown";
}

function seatPlayerType(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return seat?.player_type || "AI";
}

function seatPresence(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return seat?.presence_status || "offline";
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
  };
  return names[String(model || "").toLowerCase()] || model || "AI";
}

function readablePhase(phase) {
  const map = {
    WAITING_START: "Ready / 准备开始",
    WOLF_DISCUSSION: "Wolf Discussion / 狼人讨论",
    wolf_discussion: "Wolf Discussion / 狼人讨论",
    WOLF_KILL: "Wolf Kill / 狼人确认目标",
    wolf_kill: "Wolf Kill / 狼人确认目标",
    NIGHT: "Night / 夜晚",
    night: "Night / 夜晚",
    WOLF_ACTION: "Wolf Action / 狼人行动",
    wolf_action: "Wolf Action / 狼人行动",
    SEER_ACTION: "Seer Action / 预言家行动",
    seer_action: "Seer Action / 预言家行动",
    WITCH_ACTION: "Witch Action / 女巫行动",
    witch_action: "Witch Action / 女巫行动",
    DAY_ANNOUNCEMENT: "Day Announcement / 天亮公布",
    announce_death: "Day Announcement / 天亮公布",
    DISCUSSION: "Discussion / 发言讨论",
    discussion: "Discussion / 发言讨论",
    VOTING: "Voting / 投票",
    voting: "Voting / 投票",
    EXECUTE: "Execution / 放逐结算",
    EXECUTION: "Execution / 放逐结算",
    execute: "Execution / 放逐结算",
    execute_player: "Execution / 放逐结算",
    LAST_WORD: "Last Word / 遗言",
    last_word: "Last Word / 遗言",
    GAME_END: "Game End / 游戏结束",
  };
  return map[phase] || "In Progress / 进行中";
}
function dayNightLabel() {
  if (NIGHT_PHASES.has(gamePhase.value)) return "Night / 夜晚";
  if (DAY_PHASES.has(gamePhase.value)) return "Day / 白天";
  return "Ready / 准备";
}

function messageTitle(message) {
  if (message.message_type === "PLAYER_SPEECH" || message.message_type === "THINKING") {
    return `Seat ${message.seat_number} · ${seatModel(message.seat_number)}`;
  }
  if (message.message_type === "GOD_MESSAGE") return "God / 上帝";
  if (message.message_type === "SYSTEM") return "System / 系统";
  if (message.message_type === "SYSTEM_ANNOUNCEMENT") return "System Announcement / 系统公告";
  if (message.message_type === "ANNOUNCEMENT") return "Announcement / 公告";
  if (message.message_type === "VOTE_RESULT") return "Vote Result / 投票结果";
  if (message.message_type === "LAST_WORD") return `Seat ${message.seat_number || ""} Last Word / 遗言`;
  if (message.message_type === "GAME_RESULT") return "Game Result / 游戏结果";
  return message.speaker || "Message / 消息";
}

function messageAvatar(message) {
  if (message.message_type === "PLAYER_SPEECH" || message.message_type === "THINKING") {
    return `S${message.seat_number}`;
  }
  if (message.message_type === "GOD_MESSAGE") return "G";
  if (message.message_type === "VOTE_RESULT") return "V";
  return "!";
}

function primaryAction() {
  const status = phaseStatus.value;
  if (status?.phase === "WOLF_DISCUSSION") {
    return { label: "End Wolf Discussion / 结束狼人讨论", event: "generate-night" };
  }
  if (status?.phase === "WOLF_KILL") {
    return { label: "Confirm Wolf Kill / 确认狼人目标", event: "generate-night" };
  }
  if (status?.phase === "SEER_ACTION") {
    return { label: "Let Seer Act / 让预言家行动", event: "generate-night" };
  }
  if (status?.phase === "WITCH_ACTION") {
    return { label: "Let Witch Act / 让女巫行动", event: "generate-night" };
  }
  if (status?.phase === "DISCUSSION") {
    return { label: "Next Speaker / 下一位发言", event: "generate-speech" };
  }
  if (status?.phase === "VOTING") {
    return { label: "Start Vote / 开始投票", event: "generate-vote" };
  }
  const phase = gamePhase.value;
  if (phase === "WAITING_START") {
    return { label: "Start Game / 开始游戏", event: "god-start" };
  }
  if (["NIGHT", "night", "WOLF_ACTION", "wolf_action", "SEER_ACTION", "seer_action", "WITCH_ACTION", "witch_action"].includes(phase)) {
    return { label: "Generate Night Action / 生成夜晚行动", event: "generate-night" };
  }
  if (phase === "DISCUSSION" || phase === "discussion") {
    return { label: "Next Speaker / 下一位发言", event: "generate-speech" };
  }
  if (["SHERIFF_SIGNUP", "SHERIFF_SPEECH", "SHERIFF_VOTING", "SHERIFF_RESULT", "SHERIFF_BADGE_DECISION"].includes(phase)) {
    return { label: "Continue Sheriff Flow / 继续警长流程", event: "god-advance" };
  }
  if (phase === "VOTING" || phase === "voting") {
    return { label: "Start AI Vote / 开始 AI 投票", event: "generate-vote" };
  }
  return { label: "Advance Phase / 推进阶段", event: "god-advance" };
}
function secondaryActions() {
  const phase = gamePhase.value;
  if (["WOLF_ACTION", "wolf_action", "NIGHT", "night"].includes(phase)) {
    return [
      { label: "Wolf Group Chat / 狼队群聊", event: "open-wolf-chat" },
      { label: "Advance / 推进", event: "god-advance" },
    ];
  }
  if (phase === "DISCUSSION" || phase === "discussion") {
    return [
      { label: "Refresh Chat / 刷新大厅", event: "refresh-conversation" },
      { label: "Live Events / 实时事件", event: "live" },
    ];
  }
  if (phase === "VOTING" || phase === "voting") {
    return [
      { label: "Manual Vote / 手动投票", event: "start-vote" },
      { label: "Advance / 推进", event: "god-advance" },
    ];
  }
  return [
    { label: "Refresh Chat / 刷新大厅", event: "refresh-conversation" },
    { label: "Live Events / 实时事件", event: "live" },
  ];
}

function submitGodMessage() {
  const content = godMessage.value.trim();
  if (!content) return;
  emit("send-god-message", content);
  godMessage.value = "";
}

function openSeatChat(seatNumber) {
  emit("open-private-chat", { seatNumber });
}

function submitPrivateMessage() {
  const content = privateMessage.value.trim();
  if (!content || !props.privateChat?.id) return;
  emit("send-private-message", { chatId: props.privateChat.id, content });
  privateMessage.value = "";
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
    <header class="status-bar">
      <div>
        <span class="eyebrow">AI Werewolf / AI狼人杀</span>
        <h2>Day {{ state?.day || 1 }} · {{ dayNightLabel() }}</h2>
      </div>
      <div class="status-pills">
        <span>{{ readablePhase(gamePhase) }}</span>
        <span>Alive {{ aliveCount }}/{{ totalPlayers }} · 存活 {{ aliveCount }}/{{ totalPlayers }}</span>
        <span v-if="currentSeat">Current Seat {{ currentSeat }} · {{ seatModel(currentSeat) }}</span>
      </div>
    </header>

    <section v-if="phaseStatus" class="phase-bar">
      <div class="phase-summary">
        <div>
          <span class="eyebrow">Game Phase / 游戏阶段</span>
          <h3>{{ phaseStatus.phase_display_name }}</h3>
          <p>{{ phaseStatus.god_hint }}</p>
        </div>
        <div class="phase-next">
          <span>Next / 下一步</span>
          <strong>{{ phaseStatus.next_phase_display_name || "Game End / 游戏结束" }}</strong>
        </div>
      </div>
      <div class="phase-progress">
        <span
          v-for="step in phaseStatus.progress"
          :key="step.phase"
          class="phase-step"
          :class="step.status"
        >
          <i>{{ step.status === "completed" ? "✓" : "" }}</i>
          {{ step.label }}
        </span>
      </div>
    </section>

    <section class="room-grid">
      <aside class="seat-column">
        <div class="panel-heading">
          <h3>Seats / 玩家席位</h3>
          <button type="button" class="ghost small" @click="showGodView = !showGodView">
            {{ showGodView ? "Player View / 玩家视角" : "God View / 上帝视角" }}
          </button>
        </div>

        <article
          v-for="seat in seats"
          :key="seat.seat_number"
          class="seat-card"
          :class="[seatStatus(seat.seat_number), { active: currentSeat === seat.seat_number }]"
          @click="openSeatChat(seat.seat_number)"
        >
          <div class="avatar">S{{ seat.seat_number }}</div>
          <div class="seat-text">
            <strong>S{{ seat.seat_number }} · {{ seatModel(seat.seat_number) }}</strong>
            <span>{{ seatStatus(seat.seat_number) === "dead" ? "Dead / 已出局" : "Alive / 存活" }}</span>
            <small v-if="showGodView">Role / 身份：{{ seatRole(seat.seat_number) }}</small>
            <small v-else>Role hidden / 身份隐藏</small>
          </div>
        </article>
      </aside>

      <main class="public-chat">
        <header class="chat-header">
          <div>
            <h3>Public Hall / 公共大厅</h3>
            <p>Only player-facing messages are shown here. / 这里只显示玩家可见内容。</p>
          </div>
          <span class="live-status">{{ liveStatus }}</span>
        </header>

        <div ref="messagesRef" class="messages" @scroll="onMessagesScroll">
          <article
            v-for="message in chatMessages"
            :key="message.display_id"
            class="message"
            :class="message.message_type"
          >
            <div class="message-avatar">{{ messageAvatar(message) }}</div>
            <div class="message-body">
              <strong>{{ messageTitle(message) }}</strong>
              <p>{{ message.content }}</p>
              <span v-if="message.message_type === 'THINKING'" class="spinner" aria-hidden="true"></span>
            </div>
          </article>

          <p v-if="!chatMessages.length" class="empty-chat">
            No public messages yet. Start the game or send a God message.
            <br />
            暂无公共消息。可以开始游戏，或以上帝身份发言。
          </p>
        </div>

        <button v-if="showNewMessages" type="button" class="new-messages" @click="scrollMessagesToBottom">
          New messages / 新消息
        </button>

        <form class="god-input" @submit.prevent="submitGodMessage">
          <input
            v-model="godMessage"
            type="text"
            placeholder="Message players... / 向玩家发言..."
          />
          <button type="submit">Send / 发送</button>
        </form>
      </main>

      <aside class="god-panel">
        <h3>God Control / 上帝控制台</h3>
        <section class="current-turn">
          <strong>Current Turn / 当前行动</strong>
          <span>Seat / 席位：{{ currentSeat || "-" }}</span>
          <span>Model / 模型：{{ currentSeat ? seatModel(currentSeat) : "-" }}</span>
          <span>Role / 身份：{{ turn.role || (currentSeat ? seatRole(currentSeat) : "-") }}</span>
          <span>Status / 状态：{{ turn.status || "WAITING" }}</span>
        </section>

        <button type="button" class="primary" @click="$emit(primaryAction().event)">
          {{ primaryAction().label }}
        </button>
        <button
          v-for="action in secondaryActions()"
          :key="action.event"
          type="button"
          class="secondary"
          @click="$emit(action.event)"
        >
          {{ action.label }}
        </button>
      </aside>
    </section>

    <aside v-if="privateChat || privateChatLoading" class="private-panel">
      <header>
        <div>
          <h3>
            {{ privateChat?.chat_type === "wolf" ? "Wolf Group Chat / 狼队群聊" : "Private Chat / 私聊" }}
          </h3>
          <p v-if="privateChat">
            Participants / 参与者：{{ privateChat.participants?.map((seat) => `S${seat}`).join(", ") }}
          </p>
        </div>
        <button type="button" class="ghost small" @click="$emit('close-private-chat')">Close / 关闭</button>
      </header>

      <div class="private-messages">
        <p v-if="privateChatLoading">Loading private chat... / 加载私聊中...</p>
        <article v-for="message in privateChat?.messages || []" :key="message.id" class="private-message">
          <strong>{{ message.speaker }}</strong>
          <p>{{ message.content }}</p>
        </article>
        <p v-if="privateChat && !privateChat.messages?.length" class="empty-chat">
          No private messages yet. / 暂无私聊消息。
        </p>
      </div>

      <form v-if="privateChat" class="god-input" @submit.prevent="submitPrivateMessage">
        <input
          v-model="privateMessage"
          type="text"
          placeholder="Send private message... / 发送私聊消息..."
        />
        <button type="submit">Send / 发送</button>
      </form>
    </aside>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }

.game-room {
  width: 100%;
  max-width: 100vw;
  overflow-x: hidden;
  display: grid;
  gap: 16px;
  color: #152033;
}

.status-bar,
.seat-column,
.public-chat,
.god-panel,
.private-panel {
  min-width: 0;
  border: 1px solid #dce3ed;
  border-radius: 18px;
  background: #fff;
  box-shadow: 0 14px 30px rgba(15, 23, 42, 0.06);
}

.status-bar {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  padding: 18px 20px;
}

.phase-bar {
  display: grid;
  gap: 14px;
  padding: 16px 18px;
  border: 1px solid #d8d5ff;
  border-radius: 18px;
  background: linear-gradient(135deg, #faf7ff, #f4f7ff);
  box-shadow: 0 12px 26px rgba(88, 80, 236, 0.08);
}

.phase-summary {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
}

.phase-summary p {
  margin-top: 4px;
  color: #586174;
  font-size: 13px;
  line-height: 1.45;
}

.phase-next {
  min-width: 190px;
  display: grid;
  gap: 4px;
  padding: 10px 12px;
  border-radius: 14px;
  background: #fff;
  border: 1px solid #e1e7f0;
}

.phase-next span {
  color: #64748b;
  font-size: 12px;
  font-weight: 800;
}

.phase-next strong {
  color: #4c1d95;
  font-size: 13px;
}

.phase-progress {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.phase-step {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 10px;
  border-radius: 999px;
  background: #edf2f7;
  color: #64748b;
  font-size: 12px;
  font-weight: 760;
}

.phase-step i {
  width: 14px;
  min-width: 14px;
  font-style: normal;
  text-align: center;
}

.phase-step.completed {
  background: #ecfdf5;
  color: #047857;
}

.phase-step.current {
  background: #ede9fe;
  color: #5b21b6;
  box-shadow: inset 0 0 0 1px #c4b5fd;
}

.eyebrow {
  display: block;
  margin-bottom: 4px;
  color: #7c3aed;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: .04em;
  text-transform: uppercase;
}

h2, h3, p { margin: 0; }
h2 { font-size: 24px; color: #172033; }
h3 { color: #172033; }

.status-pills {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
}

.status-pills span,
.live-status {
  max-width: 100%;
  padding: 7px 10px;
  border-radius: 999px;
  background: #f4f0ff;
  color: #5b21b6;
  font-size: 12px;
  font-weight: 750;
  overflow-wrap: anywhere;
}

.room-grid {
  width: 100%;
  max-width: 100vw;
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(220px, 250px) minmax(0, 1fr) minmax(260px, 310px);
  gap: 16px;
  overflow-x: hidden;
}

.seat-column,
.god-panel {
  min-height: 520px;
  padding: 16px;
}

.panel-heading,
.chat-header,
.private-panel header {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  align-items: flex-start;
}

.seat-column {
  display: grid;
  align-content: start;
  gap: 10px;
}

.seat-card {
  min-width: 0;
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr);
  gap: 10px;
  align-items: center;
  padding: 10px;
  border: 1px solid #e1e7f0;
  border-radius: 14px;
  background: #fbfcfe;
  cursor: pointer;
  transition: border-color .16s ease, transform .16s ease, background .16s ease;
}

.seat-card:hover,
.seat-card.active {
  border-color: #8b5cf6;
  background: #f7f3ff;
  transform: translateY(-1px);
}

.seat-card.dead {
  opacity: .56;
  background: #f4f4f5;
}

.avatar,
.message-avatar {
  display: grid;
  place-items: center;
  border-radius: 999px;
  background: #edf3ff;
  color: #1d4ed8;
  font-weight: 850;
  flex: none;
}

.avatar {
  width: 38px;
  height: 38px;
}

.seat-text {
  min-width: 0;
  display: grid;
  gap: 2px;
}

.seat-text strong,
.message-body strong {
  min-width: 0;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.seat-text span,
.seat-text small,
.chat-header p,
.private-panel p {
  color: #667085;
  font-size: 12px;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.public-chat {
  min-height: 640px;
  min-width: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 12px;
  padding: 16px;
  overflow: hidden;
}

.messages {
  min-width: 0;
  display: grid;
  align-content: start;
  gap: 12px;
  max-height: 660px;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 2px 4px 2px 0;
}

.message {
  width: 100%;
  min-width: 0;
  display: grid;
  grid-template-columns: 42px minmax(0, 1fr);
  gap: 12px;
  padding: 13px;
  border: 1px solid #e1e7f0;
  border-radius: 16px;
  background: #f8fafc;
}

.message-avatar {
  width: 42px;
  height: 42px;
}

.message.PLAYER_SPEECH { background: #eef4ff; }
.message.THINKING { background: #f8fafc; border-style: dashed; color: #667085; }
.message.GOD_MESSAGE { background: #f4f0ff; }
.message.ANNOUNCEMENT, .message.SYSTEM { background: #f6f8fb; }
.message.VOTE_RESULT, .message.LAST_WORD, .message.GAME_RESULT { background: #fff7ed; }

.message-body {
  min-width: 0;
  position: relative;
}

.message-body p,
.private-message p {
  margin-top: 6px;
  color: #344054;
  line-height: 1.6;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  word-break: break-word;
}

.spinner {
  display: inline-block;
  width: 16px;
  height: 16px;
  margin-top: 8px;
  border: 2px solid #c7d2fe;
  border-top-color: #4f46e5;
  border-radius: 999px;
  animation: spin .8s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

.empty-chat {
  padding: 18px;
  border: 1px dashed #d0d5dd;
  border-radius: 14px;
  color: #667085;
  text-align: center;
}

.new-messages {
  justify-self: center;
  min-height: 34px;
  margin-top: -4px;
  padding: 6px 12px;
  border: 1px solid #bfdbfe;
  border-radius: 999px;
  background: #eff6ff;
  color: #1d4ed8;
  font-weight: 800;
}

.god-input {
  min-width: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
}

input {
  min-width: 0;
  min-height: 42px;
  padding: 10px 12px;
  border: 1px solid #d0d5dd;
  border-radius: 12px;
  font: inherit;
  outline: none;
}

input:focus {
  border-color: #7c3aed;
  box-shadow: 0 0 0 3px rgba(124, 58, 237, .12);
}

.god-panel {
  display: grid;
  align-content: start;
  gap: 10px;
}

.current-turn {
  min-width: 0;
  display: grid;
  gap: 5px;
  padding: 12px;
  border: 1px solid #e9d5ff;
  border-radius: 14px;
  background: #faf5ff;
  color: #5b21b6;
  font-size: 13px;
}

.current-turn span {
  color: #475467;
  overflow-wrap: anywhere;
}

button {
  min-height: 40px;
  padding: 9px 12px;
  border: 1px solid #7c3aed;
  border-radius: 11px;
  background: #7c3aed;
  color: #fff;
  font: inherit;
  font-weight: 780;
  cursor: pointer;
}

.secondary,
.ghost {
  background: #fff;
  color: #5b21b6;
}

.ghost {
  border-color: #d8b4fe;
}

.small {
  min-height: 32px;
  padding: 6px 9px;
  font-size: 12px;
}

.private-panel {
  min-width: 0;
  padding: 16px;
}

.private-messages {
  display: grid;
  gap: 10px;
  max-height: 260px;
  margin: 14px 0;
  overflow-y: auto;
  overflow-x: hidden;
}

.private-message {
  min-width: 0;
  padding: 11px 12px;
  border: 1px solid #e1e7f0;
  border-radius: 13px;
  background: #fbfcfe;
}

@media (max-width: 1080px) {
  .room-grid {
    grid-template-columns: minmax(190px, 230px) minmax(0, 1fr);
  }
  .god-panel {
    grid-column: 1 / -1;
    min-height: auto;
  }
}

@media (max-width: 760px) {
  .status-bar,
  .panel-heading,
  .chat-header,
  .private-panel header {
    display: grid;
    justify-content: stretch;
  }
  .status-pills {
    justify-content: flex-start;
  }
  .room-grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .seat-column,
  .public-chat,
  .god-panel {
    min-height: auto;
  }
  .god-input {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>


