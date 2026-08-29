<script setup>
import { computed, nextTick, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import ModelIcon from "./ModelIcon.vue";

const props = defineProps({
  models: { type: Array, default: () => [] },
  modelValue: { type: Array, default: () => [] },
  initialCount: { type: Number, default: 3 },
  minSeats: { type: Number, default: 1 },
  allowAdd: { type: Boolean, default: true },
  showRoles: { type: Boolean, default: false },
  roles: { type: Array, default: () => [] },
  roleCounts: { type: Object, default: () => ({}) },
  enableRandomize: { type: Boolean, default: true },
});

const emit = defineEmits(["update:modelValue"]);
const { t } = useI18n();

const PERSONAS = [
  { id: "analyst", key: "participant.analyst" },
  { id: "debater", key: "participant.debater" },
  { id: "creative", key: "participant.creativePersona" },
  { id: "teacher", key: "participant.teacher" },
  { id: "researcher", key: "participant.researcher" },
  { id: "strategist", key: "participant.strategist" },
  { id: "moderator", key: "participant.moderator" },
];

const RANDOM_PERSONAS = ["analyst", "debater", "creative", "teacher", "researcher", "strategist"];
const DEFAULT_ROLES = [
  { id: "hidden", labelKey: "werewolf.hidden" },
  { id: "werewolf", labelKey: "werewolf.werewolf" },
  { id: "seer", labelKey: "werewolf.seer" },
  { id: "witch", labelKey: "werewolf.witch" },
  { id: "hunter", labelKey: "werewolf.hunter" },
  { id: "villager", labelKey: "werewolf.villager" },
];

let nextSeatId = 1;

function makeSeat(index, source = {}) {
  return {
    id: source.id || `seat-${index}`,
    seatNumber: index,
    modelId: source.modelId || source.ai_model || source.model || "",
    personaId: source.personaId || source.persona || "analyst",
    roleId: source.roleId || source.role || "hidden",
    playerType: source.playerType || source.player_type || "AI",
  };
}

function makeSeats(count) {
  return Array.from({ length: count }, (_, index) => makeSeat(index + 1));
}

function normalizeSeats(rawSeats) {
  return rawSeats.map((seat, index) => makeSeat(index + 1, seat));
}

const seats = ref(
  props.modelValue.length
    ? normalizeSeats(props.modelValue)
    : makeSeats(props.initialCount),
);
nextSeatId = seats.value.length + 1;
const isRandomizing = ref(false);
let syncingFromParent = false;
let emittingToParent = false;

const roleOptions = computed(() => (props.roles.length ? props.roles : DEFAULT_ROLES).map((role) => ({
  ...role,
  label: role.label || t(role.labelKey),
})));
const orderedSeats = computed(() =>
  [...seats.value].sort((first, second) => first.seatNumber - second.seatNumber),
);

function seatsSignature(value) {
  return JSON.stringify(normalizeSeats(asArray(value)));
}

function asArray(value) {
  return Array.isArray(value) ? value : [];
}

watch(
  () => props.modelValue,
  (nextValue) => {
    if (emittingToParent || !Array.isArray(nextValue) || !nextValue.length) return;
    const normalized = normalizeSeats(nextValue);
    if (seatsSignature(normalized) === seatsSignature(seats.value)) return;
    syncingFromParent = true;
    seats.value = normalized;
    nextSeatId = seats.value.length + 1;
    nextTick(() => {
      syncingFromParent = false;
    });
  },
  { deep: true },
);

watch(
  () => props.initialCount,
  (count) => {
    if (!props.modelValue.length) resizeSeats(count);
  },
);

watch(
  seats,
  (nextValue) => {
    if (syncingFromParent) return;
    const normalized = normalizeSeats(nextValue);
    if (seatsSignature(normalized) === seatsSignature(props.modelValue)) return;
    emittingToParent = true;
    emit("update:modelValue", normalized);
    nextTick(() => {
      emittingToParent = false;
    });
  },
  { deep: true, immediate: true },
);

function modelName(modelId) {
  return props.models.find((model) => model.id === modelId)?.name || t("simulation.empty");
}

function modelById(modelId) {
  return props.models.find((model) => model.id === modelId);
}

function resizeSeats(count) {
  const targetCount = Math.max(props.minSeats, Number(count) || props.minSeats);
  const nextSeats = [...seats.value];
  while (nextSeats.length < targetCount) nextSeats.push(makeSeat(nextSeats.length + 1));
  seats.value = nextSeats.slice(0, targetCount).map((seat, index) => makeSeat(index + 1, seat));
  nextSeatId = seats.value.length + 1;
}

function addSeat() {
  seats.value.push(makeSeat(nextSeatId));
  nextSeatId += 1;
}

function removeSeat(seatId) {
  seats.value = seats.value
    .filter((seat) => seat.id !== seatId)
    .map((seat, index) => makeSeat(index + 1, seat));
  nextSeatId = seats.value.length + 1;
}

function shuffled(items) {
  const result = [...items];
  for (let index = result.length - 1; index > 0; index -= 1) {
    const swapIndex = Math.floor(Math.random() * (index + 1));
    [result[index], result[swapIndex]] = [result[swapIndex], result[index]];
  }
  return result;
}

function randomizeRoles() {
  const pool = Object.entries(props.roleCounts).flatMap(([role, count]) =>
    Array.from({ length: Number(count) || 0 }, () => role),
  );
  if (!pool.length) return;
  if (pool.length !== seats.value.length) {
    window.alert(t("simulation.roleCountMismatch"));
    return;
  }
  const rolePool = shuffled(pool);
  seats.value = seats.value.map((seat, index) => ({ ...seat, roleId: rolePool[index] }));
}

function randomizeModels() {
  if (!props.models.length) return;
  const modelPool = shuffled(props.models);
  seats.value = seats.value.map((seat, index) => ({
    ...seat,
    modelId: modelPool[index % modelPool.length].id,
  }));
}

function randomizePersonas() {
  seats.value = seats.value.map((seat) => ({
    ...seat,
    personaId: RANDOM_PERSONAS[Math.floor(Math.random() * RANDOM_PERSONAS.length)],
  }));
}

function shuffleSeats() {
  const eligible = seats.value.filter((seat) => seat.playerType !== "HUMAN");
  const shuffledBundles = shuffled(eligible.map((seat) => ({
    modelId: seat.modelId,
    personaId: seat.personaId,
    roleId: seat.roleId,
  })));
  let bundleIndex = 0;
  seats.value = seats.value.map((seat) => {
    if (seat.playerType === "HUMAN") return seat;
    const bundle = shuffledBundles[bundleIndex];
    bundleIndex += 1;
    return { ...seat, ...bundle };
  });
}

function randomizeAll() {
  randomizeRoles();
  randomizeModels();
  randomizePersonas();
  shuffleSeats();
}

function runRandomize(action) {
  if (isRandomizing.value) return;
  isRandomizing.value = true;
  try {
    action();
  } finally {
    nextTick(() => {
      isRandomizing.value = false;
    });
  }
}
</script>

<template>
  <section class="seat-manager">
    <div class="seat-header">
      <div>
        <h2>{{ t("simulation.seatManagement") }}</h2>
        <p>{{ t("simulation.seatManagementDescription") }}</p>
      </div>
      <div class="seat-actions">
        <button v-if="enableRandomize" type="button" class="primary-random" :disabled="isRandomizing" @click="runRandomize(randomizeAll)">{{ t("simulation.randomizeAll") }}</button>
        <button v-if="enableRandomize && showRoles" type="button" :disabled="isRandomizing" @click="runRandomize(randomizeRoles)">{{ t("simulation.randomizeRoles") }}</button>
        <button v-if="enableRandomize" type="button" :disabled="isRandomizing" @click="runRandomize(randomizeModels)">{{ t("simulation.randomizeModels") }}</button>
        <button v-if="enableRandomize" type="button" :disabled="isRandomizing" @click="runRandomize(randomizePersonas)">{{ t("simulation.randomizePersonas") }}</button>
        <button v-if="enableRandomize" type="button" :disabled="isRandomizing" @click="runRandomize(shuffleSeats)">{{ t("simulation.shuffleSeats") }}</button>
        <button v-if="allowAdd" type="button" :disabled="isRandomizing" @click="addSeat">{{ t("simulation.addSeat") }}</button>
      </div>
    </div>

    <div class="seat-list">
      <article v-for="seat in orderedSeats" :key="seat.id" class="seat-card">
        <header>
          <strong>{{ t("simulation.seat", { number: seat.seatNumber }) }}</strong>
          <span class="seat-model">
            <ModelIcon
              v-if="seat.modelId"
              :model="modelById(seat.modelId)"
              :model-id="seat.modelId"
              :size="24"
            />
            {{ modelName(seat.modelId) }}
          </span>
        </header>

        <label>
          {{ t("simulation.aiModel") }}
          <select v-model="seat.modelId">
            <option value="">{{ t("simulation.empty") }}</option>
            <option v-for="model in models" :key="model.id" :value="model.id">
              {{ model.name }}{{ model.is_custom ? ` [${t("common.custom")}]` : "" }}
            </option>
          </select>
        </label>

        <label>
          {{ t("simulation.persona") }}
          <select v-model="seat.personaId">
            <option v-for="persona in PERSONAS" :key="persona.id" :value="persona.id">
              {{ t(persona.key) }}
            </option>
          </select>
        </label>

        <label v-if="showRoles">
          {{ t("simulation.role") }}
          <select v-model="seat.roleId">
            <option v-for="role in roleOptions" :key="role.id" :value="role.id">
              {{ role.label }}
            </option>
          </select>
        </label>

        <label>
          {{ t("simulation.playerType") }}
          <select v-model="seat.playerType">
            <option value="AI">AI</option>
            <option value="HUMAN">HUMAN</option>
          </select>
        </label>

        <button
          type="button"
          class="remove"
          :disabled="seats.length <= minSeats"
          @click="removeSeat(seat.id)"
        >
          {{ t("simulation.remove") }}
        </button>
      </article>
    </div>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.seat-manager { margin-top: 22px; padding: 22px; border: 1px solid #dce3ed; border-radius: 16px; background: #fff; }
.seat-header { display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; margin-bottom: 16px; }
h2 { margin: 0 0 6px; color: #172033; font-size: 22px; line-height: 1.25; }
h2 span { color: #526174; font-size: .72em; }
p { margin: 0; color: #667085; line-height: 1.55; }
.seat-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; max-width: 620px; }
.seat-actions button, .remove { padding: 9px 12px; border: 1px solid #2563eb; border-radius: 8px; background: #fff; color: #1d4ed8; font: inherit; font-size: 13px; font-weight: 750; cursor: pointer; }
.seat-actions .primary-random { background: #2563eb; color: #fff; }
.seat-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
.seat-card { display: grid; gap: 13px; padding: 15px; border: 1px solid #d8e0ec; border-radius: 12px; background: #fbfcfe; }
.seat-card header { display: flex; justify-content: space-between; gap: 12px; align-items: center; }
.seat-model { display: inline-flex; gap: 7px; align-items: center; min-width: 0; }
.seat-card header span { color: #667085; font-size: 13px; }
label { display: grid; gap: 6px; color: #475467; font-size: 13px; font-weight: 700; }
select { width: 100%; padding: 9px 10px; border: 1px solid #bbc4d0; border-radius: 8px; background: #fff; color: #172033; font: inherit; }
.remove { justify-self: start; border-color: #f0b4ae; color: #b42318; }
button:disabled { cursor: not-allowed; opacity: .55; }
@media (max-width: 900px) { .seat-list { grid-template-columns: 1fr; } .seat-header { flex-direction: column; } .seat-actions { justify-content: flex-start; } }
</style>
