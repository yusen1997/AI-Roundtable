<script setup>
import { computed, nextTick, ref, watch } from "vue";
import ModelIcon from "./ModelIcon.vue";
import { activeThinkingSeatNumbers } from "../utils/werewolfThinking.js";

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
  "confirm-game-end",
]);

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
const voteVoters = ref([]);
const showAdvancedTools = ref(false);
const inspectorSeat = ref(1);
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
const thinkingSeatNumbers = computed(() => activeThinkingSeatNumbers(props.events, props.thinkingSeats));
const publicMessages = computed(() => (
  (props.conversation || [])
    .filter((message) => PUBLIC_TYPES.has(message.message_type))
    .map((message) => ({
      ...message,
      display_id: message.id || `${message.message_type}-${message.timestamp}-${message.seat_number || "system"}`,
    }))
));
const generationFailureMessages = computed(() => (
  (props.events || [])
    .filter((event) => event.event_type === "AI_GENERATION_FAILED")
    .map((event, index) => ({
      display_id: `generation-failed-${event.timestamp || index}-${event.payload?.seat_number || "unknown"}`,
      message_type: "GENERATION_FAILED",
      speaker: "System / 系统",
      seat_number: event.payload?.seat_number,
      content: event.payload?.message || "AI generation failed. / AI发言失败。",
      timestamp: event.timestamp,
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
  const messages = [...publicMessages.value, ...generationFailureMessages.value]
    .sort((a, b) => messageTime(a) - messageTime(b));
  for (const seatNumber of thinkingSeatNumbers.value) {
    messages.push({
      display_id: `thinking-${seatNumber}`,
      message_type: "THINKING",
      speaker: `Seat ${seatNumber}`,
      seat_number: seatNumber,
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
  { id: "private", label: "Private Chat / 私聊", hint: "God ↔ selected seat / 上帝与指定玩家" },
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
  if (activeChannel.value === "private") {
    return `Private Chat · Seat ${selectedPrivateSeat.value} / 私聊 · ${selectedPrivateSeat.value}号`;
  }
  return channels.value.find((channel) => channel.id === activeChannel.value)?.label || "Channel / 频道";
}

function messageTitle(message) {
  if (message.message_type === "PLAYER_SPEECH" || message.message_type === "THINKING") {
    return `Seat ${message.seat_number} · ${seatModel(message.seat_number)}`;
  }
  if (message.message_type === "GENERATION_FAILED") return `Seat ${message.seat_number || ""} Failed / 发言失败`;
  if (message.message_type === "GOD_MESSAGE") return "God / 上帝";
  if (message.message_type === "PRIVATE") return message.speaker || "Private / 私聊";
  if (message.message_type === "VOTE_RESULT") return "Vote Count / 投票统计";
  if (message.message_type === "LAST_WORD") return `Seat ${message.seat_number || ""} Last Word / 遗言`;
  if (message.message_type === "GAME_RESULT") return "Game Result / 游戏结果";
  return message.speaker || "System / 系统";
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
            <i
              v-if="channel.id !== 'public' && (
                privateChat?.chat_type === channel.id
                || (channel.id === 'private' && (privateChat?.chat_type === `private:seat${selectedPrivateSeat}` || privateChat?.chat_type === 'god_seat'))
              )"
            >●</i>
          </button>
          <label v-if="activeChannel === 'private'" class="compact-label">
            Private Seat / 私聊玩家
            <select v-model.number="selectedPrivateSeat" @change="onPrivateSeatChange">
              <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">
                Seat {{ seat.seat_number }} · {{ seatModel(seat.seat_number) }}
              </option>
            </select>
          </label>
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
          <label class="compact-label">
            Selected Seat / 当前玩家
            <select v-model.number="toolSeat">
              <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">
                Seat {{ seat.seat_number }} · {{ seatModel(seat.seat_number) }}
              </option>
            </select>
          </label>
          <div class="tool-grid">
            <button type="button" @click="requestAiReply">Generate Reply / 生成发言</button>
            <button type="button" class="secondary" @click="$emit('mark-dead', { seat: toolSeat })">Mark Dead / 标记出局</button>
            <button type="button" class="secondary" @click="$emit('mark-alive', { seat: toolSeat })">Mark Alive / 标记存活</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>Voting / 投票</h3>
          <p>Select voters, or leave empty for all alive players.<br />可选择投票玩家；不选则默认所有存活玩家。</p>
          <div class="seat-checks">
            <label v-for="seat in aliveSeats" :key="seat.seat_number">
              <input
                type="checkbox"
                :checked="voteVoters.includes(seat.seat_number)"
                @change="toggleVoteVoter(seat.seat_number)"
              />
              Seat {{ seat.seat_number }}
            </label>
          </div>
          <div class="tool-grid">
            <button type="button" class="secondary" @click="$emit('start-v5-vote', { voters: selectedVoteVoters() })">Start Vote / 开始收票</button>
            <button type="button" class="secondary" @click="$emit('collect-v5-votes', { voters: selectedVoteVoters() })">Start AI Vote / 开始AI投票</button>
          </div>
        </section>

        <section class="assistant-card">
          <h3>Quick Records / 快速记录</h3>
          <label class="compact-label">
            Wolf Actor / 狼人行动者
            <select v-model.number="wolfKillActor">
              <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
            </select>
          </label>
          <label class="compact-label">
            Kill Target / 击杀目标
            <select v-model.number="wolfKillTarget">
              <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
            </select>
          </label>
          <button type="button" class="secondary" @click="$emit('record-wolf-kill', { actorSeat: wolfKillActor, target: wolfKillTarget })">Record Wolf Kill / 记录狼刀</button>

          <details>
            <summary>Seer / Witch Records · 预言家 / 女巫记录</summary>
            <label class="compact-label">
              Seer Actor / 预言家
              <select v-model.number="seerActor">
                <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
              </select>
            </label>
            <label class="compact-label">
              Check Target / 查验目标
              <select v-model.number="seerTarget">
                <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
              </select>
            </label>
            <button type="button" class="secondary" @click="$emit('record-seer-check', { actorSeat: seerActor, target: seerTarget })">Record Seer Check / 记录查验</button>

            <label class="compact-label">
              Witch Actor / 女巫
              <select v-model.number="witchActor">
                <option v-for="seat in aliveSeats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
              </select>
            </label>
            <label class="compact-label">
              Witch Target / 女巫目标
              <select v-model.number="witchTarget">
                <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
              </select>
            </label>
            <div class="inline-row">
              <select v-model="witchAction">
                <option value="save">Save / 救</option>
                <option value="poison">Poison / 毒</option>
                <option value="skip">Skip / 不用药</option>
              </select>
              <button type="button" class="secondary" @click="$emit('record-witch-action', { actorSeat: witchActor, actionType: witchAction, target: witchTarget })">
                Record Witch / 记录女巫
              </button>
            </div>
          </details>
        </section>

        <section class="assistant-card">
          <button type="button" class="ghost" @click="showAdvancedTools = !showAdvancedTools">
            Advanced / 高级 {{ showAdvancedTools ? "▲" : "▼" }}
          </button>
          <div v-if="showAdvancedTools" class="advanced-stack">
            <label class="compact-label">
              Context Inspector Seat / 上下文检查座位
              <select v-model.number="inspectorSeat">
                <option v-for="seat in seats" :key="seat.seat_number" :value="seat.seat_number">Seat {{ seat.seat_number }}</option>
              </select>
            </label>
            <button type="button" class="secondary" @click="$emit('load-context-inspector', { seat: inspectorSeat })">
              Inspect Context / 检查上下文
            </button>
            <div v-if="contextInspector" class="inspector-box">
              <strong>
                Seat {{ contextInspector.seat_number }} · {{ contextInspector.role }}
                <br />
                {{ contextInspector.alive ? "Alive / 存活" : "Dead / 已出局" }}
              </strong>
              <p v-for="(source, name) in contextInspector.visible_sources" :key="name">
                {{ name }}:
                {{ source.visible ? "YES / 可见" : "NO / 不可见" }}
                · {{ source.count }} message(s)
              </p>
            </div>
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
.message.GENERATION_FAILED { background: #fff7ed; border-color: #fed7aa; }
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
