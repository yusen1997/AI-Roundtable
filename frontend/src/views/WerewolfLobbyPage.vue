<script setup>
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import SimulationSeatManager from "../components/SimulationSeatManager.vue";
import { apiRequest } from "../utils/api.js";
import { safeText } from "../utils/i18nSafe.js";

defineProps({
  models: { type: Array, default: () => [] },
});

const router = useRouter();
const { t } = useI18n();
const playerCount = ref(9);
const hasBadge = ref(false);
const hasGuard = ref(false);
const hasWitch = ref(true);
const hasHunter = ref(true);
const seats = ref([]);
const errorMessage = ref("");
const isCreating = ref(false);

const ROLE_OPTIONS = [
  { id: "hidden", labelKey: "werewolf.hidden" },
  { id: "werewolf", labelKey: "werewolf.werewolf" },
  { id: "seer", labelKey: "werewolf.seer" },
  { id: "witch", labelKey: "werewolf.witch" },
  { id: "guard", labelKey: "werewolf.guard" },
  { id: "hunter", labelKey: "werewolf.hunter" },
  { id: "villager", labelKey: "werewolf.villager" },
];
const translatedRoleOptions = computed(() => ROLE_OPTIONS.map((role) => ({
  ...role,
  label: t(role.labelKey),
})));
const roleLabelMap = computed(() => Object.fromEntries(
  ROLE_OPTIONS.map((role) => [role.id, t(role.labelKey)]),
));

const roleCounts = computed(() => {
  const count = Number(playerCount.value);
  const wolves = Math.max(1, Math.floor(count / 3));
  const seer = count >= 6 ? 1 : 0;
  const witch = hasWitch.value && count >= 6 ? 1 : 0;
  const hunter = hasHunter.value && count >= 8 ? 1 : 0;
  const guard = hasGuard.value ? 1 : 0;
  return {
    werewolf: wolves,
    seer,
    witch,
    guard,
    hunter,
    villager: Math.max(0, count - wolves - seer - witch - guard - hunter),
  };
});

function playerPayload() {
  return seats.value.map((seat) => ({
    model: seat.modelId,
    ai_model: seat.modelId,
    provider: seat.modelId,
    persona: seat.personaId || "analyst",
    role: seat.roleId || "hidden",
    player_type: seat.playerType || "AI",
  }));
}

async function createGame() {
  if (isCreating.value) return;
  errorMessage.value = "";
  isCreating.value = true;
  try {
    const payload = await apiRequest("/api/werewolf/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        player_count: Number(playerCount.value),
        config: {
          roles: roleCounts.value,
          has_badge: hasBadge.value,
          has_guard: hasGuard.value,
          has_witch: hasWitch.value,
          has_hunter: hasHunter.value,
          tie_mode: "random",
        },
        players: playerPayload(),
      }),
    });
    if (!payload?.simulation_id) throw new Error(t("werewolf.failedCreateGame"));
    router.push(`/simulation/werewolf/${payload.simulation_id}`);
  } catch (error) {
    console.error("[Werewolf UI] create game failed", error);
    errorMessage.value = error instanceof Error ? safeText(error.message) : t("werewolf.failedCreateGame");
  } finally {
    isCreating.value = false;
  }
}
</script>

<template>
  <main class="werewolf-lobby">
    <section class="shell">
      <nav class="breadcrumb">{{ t("werewolf.lobbyBreadcrumb") }}</nav>
      <header>
        <span class="eyebrow">{{ t("simulation.werewolf") }}</span>
        <h1>{{ t("werewolf.lobbyTitle") }}</h1>
        <p>{{ t("werewolf.lobbySubtitle") }}</p>
      </header>

      <section class="config-card">
        <label>
          {{ t("werewolf.playerCount") }}
          <input v-model.number="playerCount" type="number" min="3" max="12" />
        </label>
        <label class="check"><input v-model="hasBadge" type="checkbox" /> {{ t("werewolf.sheriffBadge") }}</label>
        <label class="check"><input v-model="hasGuard" type="checkbox" /> {{ t("werewolf.guard") }}</label>
        <label class="check"><input v-model="hasWitch" type="checkbox" /> {{ t("werewolf.witch") }}</label>
        <label class="check"><input v-model="hasHunter" type="checkbox" /> {{ t("werewolf.hunter") }}</label>
      </section>

      <div class="roles-preview">
        <span v-for="(count, role) in roleCounts" :key="role">{{ roleLabelMap[role] || role }}: <strong>{{ count }}</strong></span>
      </div>

      <SimulationSeatManager
        v-model="seats"
        :models="models"
        :initial-count="playerCount"
        :min-seats="3"
        :roles="translatedRoleOptions"
        :role-counts="roleCounts"
        show-roles
      />

      <button class="create-button" :disabled="isCreating" @click="createGame">
        {{ isCreating ? t("werewolf.creating") : t("werewolf.startGame") }}
      </button>
      <p v-if="errorMessage" class="error">{{ safeText(errorMessage) }}</p>
    </section>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.werewolf-lobby { min-height: 100vh; padding: 44px 18px; background: #f4f6fa; color: #152033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.shell { width: min(1120px, 100%); margin: 0 auto; }
.breadcrumb { margin-bottom: 16px; color: #667085; font-size: 13px; line-height: 1.45; }
.eyebrow { color: #7c3aed; font-size: 12px; font-weight: 800; letter-spacing: .16em; }
h1 { margin: 10px 0 12px; color: #101828; font-size: clamp(34px, 5vw, 58px); line-height: 1.05; }
h1 span { color: #7c3aed; font-size: .62em; }
p { margin: 0; color: #667085; line-height: 1.6; }
.config-card { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-top: 22px; padding: 18px; border: 1px solid #dce3ed; border-radius: 16px; background: #fff; }
label { display: grid; gap: 6px; color: #475467; font-size: 13px; font-weight: 750; }
.check { display: flex; gap: 8px; align-items: center; padding: 11px; border: 1px solid #dce3ed; border-radius: 10px; background: #fff; }
input { width: 100%; padding: 10px 11px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; }
.roles-preview { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.roles-preview span { padding: 8px 10px; border-radius: 999px; background: #eef4ff; color: #244589; font-size: 13px; }
.create-button { margin-top: 20px; min-height: 46px; padding: 11px 18px; border: 1px solid #7c3aed; border-radius: 10px; background: #7c3aed; color: #fff; font: inherit; font-weight: 800; cursor: pointer; }
.error { margin-top: 12px; color: #b42318; white-space: pre-line; }
@media (max-width: 900px) { .config-card { grid-template-columns: 1fr; } }
</style>
