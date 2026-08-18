<script setup>
const rounds = defineModel("rounds", { required: true });
const discussionStyle = defineModel("discussionStyle", { required: true });
const responseStyle = defineModel("responseStyle", { required: true });

defineProps({
  disabled: { type: Boolean, default: false },
});
</script>

<template>
  <div class="settings-grid">
    <div class="field">
      <label for="rounds">Rounds<br /><span>讨论轮数</span></label>
      <input id="rounds" v-model.number="rounds" type="number" min="1" max="10" :disabled="disabled" />
    </div>

    <div class="field response-style-field">
      <label>Response Style<br /><span>回复风格</span></label>
      <div class="response-style-list">
        <label><input v-model="responseStyle" type="radio" value="short" :disabled="disabled" /><span><strong>Short / 简洁</strong><small>用最精简的文字回答，只保留核心观点。</small></span></label>
        <label><input v-model="responseStyle" type="radio" value="normal" :disabled="disabled" /><span><strong>Normal / 标准</strong><small>正常回复，提供清晰观点和必要解释。</small></span></label>
        <label><input v-model="responseStyle" type="radio" value="detailed" :disabled="disabled" /><span><strong>Detailed / 详细</strong><small>深入分析问题，提供完整推理、背景和案例。</small></span></label>
        <label><input v-model="responseStyle" type="radio" value="unlimited" :disabled="disabled" /><span><strong>Unlimited / 自由发挥</strong><small>No application-level response length limit. Let the model decide the appropriate response length within provider limits.<br />不设置应用层回复长度限制，由模型在服务商允许范围内自行决定回答长度。</small></span></label>
      </div>
    </div>

    <div class="field">
      <label>Discussion Mode<br /><span>讨论模式</span></label>
      <div class="style-list">
        <label class="style-option">
          <input v-model="discussionStyle" type="radio" value="meeting" :disabled="disabled" />
          <span><strong>Meeting<br />会议</strong><small>Seek agreement and build a conclusion.<br />寻求共识并形成结论。</small></span>
        </label>
        <label class="style-option">
          <input v-model="discussionStyle" type="radio" value="debate" :disabled="disabled" />
          <span><strong>Debate<br />辩论</strong><small>Challenge arguments and find weaknesses.<br />挑战观点并寻找逻辑漏洞。</small></span>
        </label>
        <label class="style-option">
          <input v-model="discussionStyle" type="radio" value="brainstorm" :disabled="disabled" />
          <span><strong>Brainstorm<br />头脑风暴</strong><small>Explore ideas and possibilities.<br />探索新的想法和可能性。</small></span>
        </label>
      </div>
    </div>
  </div>
</template>

<style scoped>
* { box-sizing: border-box; }
.settings-grid { display: grid; grid-template-columns: 140px 1fr; gap: 24px; }
.field { margin-bottom: 24px; }
.field > label { display: block; margin-bottom: 9px; color: #172033; font-weight: 750; line-height: 1.35; }
.field > label span { color: #667085; font-size: .88em; }
input[type="number"] { width: 110px; padding: 10px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; }
input:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
.style-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; }
.style-option { display: flex; gap: 10px; padding: 13px; border: 1px solid #dce1e8; border-radius: 10px; cursor: pointer; }
.style-option:has(input:checked) { border-color: #7ea3f5; background: #f4f7ff; }
.style-option span { display: grid; gap: 5px; color: #172033; line-height: 1.35; }
.style-option small { color: #667085; }
.response-style-field { grid-column: 1 / -1; }.response-style-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; }.response-style-list label { display: flex; gap: 8px; align-items: flex-start; padding: 12px; border: 1px solid #dce1e8; border-radius: 9px; cursor: pointer; }.response-style-list label:has(input:checked) { border-color: #7ea3f5; background: #f4f7ff; }.response-style-list span { display: grid; gap: 5px; line-height: 1.4; }.response-style-list small { color: #667085; }
@media (min-width: 1060px) { .response-style-list { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
@media (max-width: 650px) { .settings-grid, .style-list, .response-style-list { grid-template-columns: 1fr; } }
</style>
