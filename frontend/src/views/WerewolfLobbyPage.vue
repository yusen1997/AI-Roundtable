<script setup>
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import SimulationSeatManager from "../components/SimulationSeatManager.vue";
import { apiRequest } from "../utils/api.js";

defineProps({
  models: { type: Array, default: () => [] },
});

const router = useRouter();
const playerCount = ref(9);
const hasBadge = ref(false);
const hasWolfKing = ref(false);
const hasWitch = ref(true);
const hasHunter = ref(true);
const seats = ref([]);
const errorMessage = ref("");
const isCreating = ref(false);

const ROLE_OPTIONS = [
  { id: "hidden", label: "Hidden / 隐藏" },
  { id: "werewolf", label: "Werewolf / 狼人" },
  { id: "seer", label: "Seer / 预言家" },
  { id: "witch", label: "Witch / 女巫" },
  { id: "hunter", label: "Hunter / 猎人" },
  { id: "villager", label: "Villager / 村民" },
];

const roleCounts = computed(() => {
  const count = Number(playerCount.value);
  const wolves = Math.max(1, Math.floor(count / 3));
  const seer = count >= 6 ? 1 : 0;
  const witch = hasWitch.value && count >= 6 ? 1 : 0;
  const hunter = hasHunter.value && count >= 8 ? 1 : 0;
  return {
    werewolf: wolves,
    seer,
    witch,
    hunter,
    villager: Math.max(0, count - wolves - seer - witch - hunter),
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
          has_wolf_king: hasWolfKing.value,
          has_witch: hasWitch.value,
          has_hunter: hasHunter.value,
          tie_mode: "random",
        },
        players: playerPayload(),
      }),
    });
    router.push(`/simulation/werewolf/${payload.simulation_id}`);
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to create game.\n创建游戏失败。";
  } finally {
    isCreating.value = false;
  }
}
</script>

<template>
  <main class="werewolf-lobby">
    <section class="shell">
      <nav class="breadcrumb">Home / Simulation / Werewolf<br />首页 / 模拟模式 / 狼人杀</nav>
      <header>
        <span class="eyebrow">WEREWOLF LOBBY</span>
        <h1>Werewolf Lobby<br /><span>狼人杀大厅</span></h1>
        <p>Randomize seats, models, personas, and roles before starting the game.<br />开始游戏前随机编排席位、模型、Persona 和身份。</p>
      </header>

      <section class="config-card">
        <label>
          Player Count / 玩家数量
          <input v-model.number="playerCount" type="number" min="3" max="12" />
        </label>
        <label class="check"><input v-model="hasBadge" type="checkbox" /> Sheriff Badge / 警长徽章</label>
        <label class="check"><input v-model="hasWolfKing" type="checkbox" /> Wolf King / 狼王</label>
        <label class="check"><input v-model="hasWitch" type="checkbox" /> Witch / 女巫</label>
        <label class="check"><input v-model="hasHunter" type="checkbox" /> Hunter / 猎人</label>
      </section>

      <div class="roles-preview">
        <span v-for="(count, role) in roleCounts" :key="role">{{ role }}: <strong>{{ count }}</strong></span>
      </div>

      <SimulationSeatManager
        v-model="seats"
        :models="models"
        :initial-count="playerCount"
        :min-seats="3"
        :roles="ROLE_OPTIONS"
        :role-counts="roleCounts"
        show-roles
      />

      <button class="create-button" :disabled="isCreating" @click="createGame">
        {{ isCreating ? "Creating... / 创建中……" : "Start Game / 开始游戏" }}
      </button>
      <p v-if="errorMessage" class="error">{{ errorMessage }}</p>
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
