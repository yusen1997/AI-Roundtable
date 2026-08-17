<script setup>
import { useRouter } from "vue-router";

const router = useRouter();
</script>

<template>
  <main class="simulation-page">
    <section class="simulation-shell">
      <nav class="breadcrumb">Home / Simulation<br />首页 / 模拟模式</nav>
      <header>
        <span class="eyebrow">SIMULATION</span>
        <h1>Simulation Modes<br /><span>模拟模式</span></h1>
      </header>

      <div class="simulation-grid">
        <article class="simulation-card enabled">
          <span class="card-index">01</span>
          <h2>Structured Discussion<br /><span>结构化讨论</span></h2>
          <p>Run the existing guided multi-agent discussion flow.<br />运行现有多AI结构化讨论。</p>
          <button type="button" @click="router.push('/discussion')">Open / 打开</button>
        </article>

        <article class="simulation-card enabled werewolf">
          <span class="card-index">02</span>
          <h2>Werewolf<br /><span>狼人杀</span></h2>
          <p>Hidden roles, God hosted flow, AI speech, voting, and night actions.<br />隐藏身份、上帝主持、AI发言、投票和夜晚行动。</p>
          <button type="button" @click="router.push('/simulation/werewolf')">Open Lobby / 打开大厅</button>
        </article>

        <article class="simulation-card">
          <span class="card-index">03</span>
          <h2>Coming Soon: Role Playing<br /><span>即将开放：角色扮演</span></h2>
          <p>Long-running scenes and agent roles will use the same framework.<br />长期场景和智能体角色会复用同一套框架。</p>
          <button type="button" disabled>Coming Soon / 即将开放</button>
        </article>
      </div>
    </section>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.simulation-page { min-height: 100vh; padding: 48px 22px; background: #f4f6fa; color: #152033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.simulation-shell { width: min(1120px, 100%); margin: 0 auto; }
.breadcrumb { margin-bottom: 18px; color: #667085; font-size: 13px; line-height: 1.45; }
.eyebrow { color: #2563eb; font-size: 12px; font-weight: 800; letter-spacing: .18em; }
h1 { margin: 12px 0 30px; color: #101828; font-size: clamp(34px, 5vw, 58px); line-height: 1.05; }
h1 span { color: #3567cf; font-size: .62em; }
.simulation-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 18px; }
.simulation-card { min-height: 330px; display: flex; flex-direction: column; justify-content: space-between; gap: 20px; padding: 24px; border: 1px solid #dce3ed; border-radius: 16px; background: #fff; box-shadow: 0 12px 34px rgb(29 48 78 / 6%); }
.simulation-card.enabled { border-color: #b9caf1; background: linear-gradient(145deg, #fff 50%, #edf3ff); }
.simulation-card.werewolf { border-color: #d8c7ff; background: linear-gradient(145deg, #fff 45%, #f4f0ff); }
.card-index { align-self: flex-end; color: #9ca6b5; font-size: 13px; font-weight: 750; }
h2 { margin: 0 0 12px; color: #172033; font-size: 23px; line-height: 1.25; }
h2 span { color: #526174; font-size: .72em; }
p { margin: 0; color: #667085; font-size: 14px; line-height: 1.65; }
button { min-height: 46px; padding: 10px 13px; border: 1px solid #1f5bd8; border-radius: 8px; background: #1f5bd8; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }
button:disabled { cursor: not-allowed; border-color: #dde1e8; background: #e9ecf1; color: #7f8997; }
@media (max-width: 900px) { .simulation-grid { grid-template-columns: 1fr; } }
</style>
