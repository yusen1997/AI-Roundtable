<script setup>
import { computed, nextTick, ref, watch } from "vue";
import ModelIcon from "./ModelIcon.vue";

const SOFT_PHASES = [
  { value: "night", label: "Night / 夜晚" },
  { value: "wolf_discussion", label: "Wolf Discussion / 狼人讨论" },
  { value: "seer", label: "Seer / 预言家" },
  { value: "witch", label: "Witch / 女巫" },
  { value: "hunter", label: "Hunter / 猎人" },
  { value: "day", label: "Day / 白天" },
  { value: "discussion", label: "Discussion / 发言" },
  { value: "voting", label: "Voting / 投票" },
  { value: "last_word", label: "Last Word / 遗言" },
  { value: "custom", label: "Custom / 自定义" },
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
  "queue-skip",
  "queue-stop",
  "set-soft-phase",
  "start-v5-vote",
  "collect-v5-votes",
  "mark-dead",
  "mark-alive",
  "record-wolf-kill",
  "record-seer-check",
  "record-witch-action",
  "confirm-game-end",
]);

const activeChannel = ref("public");
const messageDraft = ref("");
const customStage = ref("");
const toolSeat = ref(1);
const toolTarget = ref(1);
const witchAction = ref("save");
const messagesRef = ref(null);
const shouldStickToBottom = ref(true);
const showNewMessages = ref(false);

const v5 = computed(() => props.state?.conversation_v5 || props.godView?.conversation_v5 || {});
const queue = computed(() => v5.value.temporary_queue || {});
const seats = computed(() => {
  const list = props.godView?.seats?.length
    ? props.godView.seats
    : (props.state?.alive_players || []).map((seatNumber) => ({
        seat_number: seatNumber,
        ai_model: "AI",
        provider: "ai",
        persona: "hidden",
        alive: true,
      }));
  return [...list].sort((a, b) => a.seat_number - b.seat_number);
});
const aliveSeats = computed(() => seats.value.filter((seat) => seatStatus(seat.seat_number) !== "dead"));
const aliveCount = computed(() => props.state?.alive_players?.length || aliveSeats.value.length);
const totalPlayers = computed(() => {
  const alive = props.state?.alive_players?.length || 0;
  const dead = props.state?.dead_players?.length || 0;
  return Math.max(alive + dead, seats.value.length);
});
const currentSoftPhase = computed(() => v5.value.soft_phase || "night");
const thinkingSeatNumber = computed(() => {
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
const publicMessages = computed(() => (
  (props.conversation || [])
    .filter((message) => PUBLIC_TYPES.has(message.message_type))
    .map((message) => ({
      ...message,
      display_id: message.id || `${message.message_type}-${message.timestamp}-${message.seat_number || "system"}`,
    }))
));
const visibleMessages = computed(() => {
  if (activeChannel.value !== "public") {
    return (props.privateChat?.messages || []).map((message) => ({
      ...message,
      display_id: message.id,
      message_type: "PRIVATE",
      seat_number: message.speaker_seat,
      timestamp: message.created_at,
    }));
  }
  const messages = [...publicMessages.value];
  if (thinkingSeatNumber.value) {
    messages.push({
      display_id: `thinking-${thinkingSeatNumber.value}`,
      message_type: "THINKING",
      speaker: `Seat ${thinkingSeatNumber.value}`,
      seat_number: thinkingSeatNumber.value,
      content: "Thinking...\n正在思考……",
    });
  }
  return messages;
});
const channels = computed(() => [
  { id: "public", label: "Public Hall / 公共大厅", hint: "Everyone sees this / 所有人可见" },
  { id: "wolf", label: "Wolf Chat / 狼队群聊", hint: "God + wolves / 上帝与狼人" },
  { id: "seer", label: "Seer / 预言家", hint: "Private / 私聊" },
  { id: "witch", label: "Witch / 女巫", hint: "Private / 私聊" },
  { id: "hunter", label: "Hunter / 猎人", hint: "Private / 私聊" },
]);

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

function seatModel(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return formatModelName(seat?.ai_model || seat?.provider || "AI");
}

function seatModelId(seatNumber) {
  const seat = seats.value.find((item) => item.seat_number === seatNumber);
  return String(seat?.ai_model || seat?.provider || "").toLowerCase();
}

function seatStatus(seatNumber) {
  if (props.state?.dead_players?.includes(seatNumber)) return "dead";
  if (props.state?.alive_players?.includes(seatNumber)) return "alive";
  return seats.value.find((seat) => seat.seat_number === seatNumber)?.alive === false ? "dead" : "unknown";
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
  return names[String(model || "").toLowerCase()] || model || "AI";
}

function channelTitle() {
  return channels.value.find((channel) => channel.id === activeChannel.value)?.label || "Channel / 频道";
}

function messageTitle(message) {
  if (message.message_type === "PLAYER_SPEECH" || message.message_type === "THINKING") {
    return `Seat ${message.seat_number} · ${seatModel(message.seat_number)}`;
  }
  if (message.message_type === "GOD_MESSAGE") return "God / 上帝";
  if (message.message_type === "PRIVATE") return message.speaker || "Private / 私聊";
  if (message.message_type === "VOTE_RESULT") return "Vote Count / 投票统计";
  if (message.message_type === "LAST_WORD") return `Seat ${message.seat_number || ""} Last Word / 遗言`;
  if (message.message_type === "GAME_RESULT") return "Game Result / 游戏结果";
  return message.speaker || "System / 系统";
}

function selectChannel(channelId) {
  activeChannel.value = channelId;
  messageDraft.value = "";
  if (channelId === "public") {
    emit("close-private-chat");
  } else if (channelId === "wolf") {
    emit("open-wolf-chat");
  } else {
    emit("open-role-chat", channelId);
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
        <span class="eyebrow">Conversation Hosted Mode / 对话主持模式</span>
        <h2>Werewolf Public Hall<br /><span>狼人杀公共大厅</span></h2>
        <p>God hosts through conversation. Tools only record what has happened.<br />上帝通过聊天主持，工具只记录已经发生的事。</p>
      </div>
      <div class="hero-pills">
        <span>Alive {{ aliveCount }}/{{ totalPlayers }} · 存活 {{ aliveCount }}/{{ totalPlayers }}</span>
        <span>{{ v5.soft_phase_label || "Night / 夜晚" }}</span>
        <span>{{ liveStatus }}</span>
      </div>
    </header>

    <section class="room-grid">
      <aside class="left-panel">
        <section class="panel-block">
          <h3>Channels / 频道</h3>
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
            <i v-if="channel.id !== 'public' && privateChat?.chat_type === channel.id">●</i>
          </button>
        </section>

        <section class="panel-block">
          <h3>Seats / 玩家</h3>
          <article
            v-for="seat in seats"
            :key="seat.seat_number"
            class="seat-card"
            :class="seatStatus(seat.seat_number)"
          >
            <ModelIcon :model-id="seatModelId(seat.seat_number)" :name="seatModel(seat.seat_number)" :size="36" />
            <div>
              <strong>S{{ seat.seat_number }} · {{ seatModel(seat.seat_number) }}</strong>
              <span>{{ seatStatus(seat.seat_number) === "dead" ? "Dead / 已出局" : "Alive / 存活" }}</span>
              <small>Role / 身份：{{ seatRole(seat.seat_number) }}</small>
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
              Public knowledge comes from this hall and God announcements only.
              <br />
              公开信息只来自公共大厅与上帝公告。
            </p>
            <p v-else>
              Private channel. Hidden content is not shown in Public Hall.
              <br />
              私密频道，内容不会泄露到公共大厅。
            </p>
          </div>
          <button type="button" class="ghost small" @click="$emit('refresh-conversation')">Refresh / 刷新</button>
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
              <p>{{ message.content }}</p>
              <span v-if="message.message_type === 'THINKING'" class="spinner" />
            </div>
          </article>
          <p v-if="!visibleMessages.length" class="empty-chat">
            No messages yet. God can start with “天黑请闭眼。”
            <br />
            暂无消息。上帝可以先说：“天黑请闭眼。”
          </p>
        </div>

        <button v-if="showNewMessages" type="button" class="new-messages" @click="scrollMessagesToBottom">
          New messages / 新消息
        </button>

        <form class="message-input" @submit.prevent="submitMessage">
          <input
            v-model="messageDraft"
            type="text"
            :placeholder="activeChannel === 'public' ? 'God message, @Seat4, @all... / 上帝发言、@Seat4、@all...' : 'God private message... / 上帝私聊...'"
          />
          <button type="submit">Send / 发送</button>
        </form>
      </main>

      <aside class="god-panel">
        <section class="assistant-card">
          <span class="eyebrow">God Assistant / 上帝助手</span>
          <h3>{{ v5.soft_phase_label || "Night / 夜晚" }}</h3>
          <p>{{ v5.suggested_next_step || "Host freely. The system will only suggest and record." }}</p>
        </section>

        <section v-if="queue.active" class="assistant-card queue-card">
          <h3>Temporary Queue / 临时发言队列</h3>
          <p>Current speaker: Seat {{ queue.current || "-" }}<br />Next: Seat {{ queue.next || "-" }}</p>
          <div class="tool-grid">
            <button type="button" @click="$emit('queue-next')">Next Speaker / 下一位</button>
            <button type="button" class="secondary" @click="$emit('queue-skip')">Skip / 跳过</button>
            <button type="button" class="secondary" @click="$emit('queue-stop')">Stop / 停止</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>Current Stage / 当前提示阶段</h3>
          <select :value="currentSoftPhase" @change="onSoftPhaseChange">
            <option v-for="phase in SOFT_PHASES" :key="phase.value" :value="phase.value">{{ phase.label }}</option>
          </select>
          <div class="inline-row">
            <input v-model="customStage" type="text" placeholder="Custom stage / 自定义阶段" />
            <button type="button" class="secondary" @click="applyCustomStage">Set / 设置</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>God Tools / 上帝记录工具</h3>
          <label>Seat / 席位 <input v-model.number="toolSeat" type="number" min="1" /></label>
          <label>Target / 目标 <input v-model.number="toolTarget" type="number" min="1" /></label>
          <div class="tool-grid">
            <button type="button" @click="requestAiReply">Generate Reply / 生成发言</button>
            <button type="button" class="secondary" @click="$emit('start-v5-vote')">Start Vote / 开始收票</button>
            <button type="button" class="secondary" @click="$emit('collect-v5-votes')">Collect AI Votes / AI投票</button>
            <button type="button" class="secondary" @click="$emit('mark-dead', { seat: toolSeat })">Mark Dead / 标记出局</button>
            <button type="button" class="secondary" @click="$emit('mark-alive', { seat: toolSeat })">Mark Alive / 标记存活</button>
            <button type="button" class="secondary" @click="$emit('record-wolf-kill', { actorSeat: toolSeat, target: toolTarget })">Record Wolf Kill / 记录狼刀</button>
            <button type="button" class="secondary" @click="$emit('record-seer-check', { actorSeat: toolSeat, target: toolTarget })">Record Seer Check / 记录查验</button>
          </div>
          <div class="inline-row">
            <select v-model="witchAction">
              <option value="save">Save / 救</option>
              <option value="poison">Poison / 毒</option>
              <option value="skip">Skip / 不用药</option>
            </select>
            <button type="button" class="secondary" @click="$emit('record-witch-action', { actorSeat: toolSeat, actionType: witchAction, target: toolTarget })">
              Record Witch / 记录女巫
            </button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>Vote Count / 投票统计</h3>
          <p v-if="Object.keys(v5.vote_counts || {}).length">
            <span v-for="(count, target) in v5.vote_counts" :key="target">Seat {{ target }}: {{ count }} vote(s)<br /></span>
          </p>
          <p v-else>No votes recorded yet.<br />暂无投票。</p>
        </section>

        <section v-if="v5.possible_winner" class="assistant-card warning">
          <h3>Possible Game End / 可能已满足胜利条件</h3>
          <p>System detects possible winner: {{ v5.possible_winner }}.<br />系统检测到可能获胜方：{{ v5.possible_winner }}。</p>
          <button type="button" @click="$emit('confirm-game-end', { winningTeam: v5.possible_winner })">
            Confirm Game End / 确认结束
          </button>
        </section>

        <button type="button" class="ghost" @click="$emit('live')">Live Events / 实时事件</button>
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
.channel-button small, .seat-card span, .seat-card small, .chat-header p, .assistant-card p, label { color: #667085; font-size: 12px; line-height: 1.45; }
.channel-button i { position: absolute; right: 10px; top: 10px; color: #7c3aed; font-style: normal; }
.seat-card { grid-template-columns: 38px minmax(0, 1fr) auto; align-items: center; }
.seat-card.dead { opacity: .56; background: #f4f4f5; }
.seat-card button { min-height: 30px; padding: 4px 8px; border-radius: 999px; }
.chat-panel { min-height: 720px; display: grid; grid-template-rows: auto minmax(0, 1fr) auto; gap: 12px; padding: 16px; }
.chat-header { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; }
.messages { display: grid; align-content: start; gap: 12px; max-height: 660px; overflow-y: auto; padding-right: 4px; }
.message { display: grid; grid-template-columns: 42px minmax(0, 1fr); gap: 12px; padding: 13px; border: 1px solid #e1e7f0; border-radius: 16px; background: #f8fafc; }
.message.PLAYER_SPEECH { background: #eef4ff; }
.message.THINKING { background: #f8fafc; border-style: dashed; }
.message.GOD_MESSAGE { background: #f4f0ff; }
.message.PRIVATE { background: #fff7ed; }
.message-avatar { display: grid; place-items: center; width: 42px; height: 42px; border-radius: 999px; background: #edf3ff; color: #1d4ed8; font-weight: 850; }
.message-body { min-width: 0; }
.message-body p { margin-top: 6px; color: #344054; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.spinner { display: inline-block; width: 16px; height: 16px; margin-top: 8px; border: 2px solid #c7d2fe; border-top-color: #4f46e5; border-radius: 999px; animation: spin .8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.empty-chat { padding: 18px; border: 1px dashed #d0d5dd; border-radius: 14px; color: #667085; text-align: center; }
.new-messages { justify-self: center; min-height: 34px; margin-top: -4px; padding: 6px 12px; border: 1px solid #bfdbfe; border-radius: 999px; background: #eff6ff; color: #1d4ed8; }
.message-input, .inline-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
.assistant-card { display: grid; gap: 10px; padding: 13px; box-shadow: none; }
.assistant-card.warning { border-color: #fdba74; background: #fff7ed; }
.tool-grid { display: grid; gap: 8px; }
input, select { min-width: 0; min-height: 40px; padding: 9px 10px; border: 1px solid #d0d5dd; border-radius: 11px; font: inherit; }
button { min-height: 40px; padding: 9px 12px; border: 1px solid #7c3aed; border-radius: 11px; background: #7c3aed; color: #fff; font: inherit; font-weight: 800; cursor: pointer; }
.secondary, .ghost { background: #fff; color: #5b21b6; }
.ghost { border-color: #d8b4fe; }
.small { min-height: 32px; padding: 6px 9px; font-size: 12px; }
@media (max-width: 1120px) { .room-grid { grid-template-columns: 230px minmax(0, 1fr); } .god-panel { grid-column: 1 / -1; } }
@media (max-width: 760px) { .hero, .chat-header { display: grid; } .hero-pills { justify-content: flex-start; } .room-grid { grid-template-columns: minmax(0, 1fr); } .message-input, .inline-row { grid-template-columns: minmax(0, 1fr); } }
</style>
