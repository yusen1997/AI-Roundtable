<script setup>
defineProps({
  events: { type: Array, default: () => [] },
});

function eventTitle(event) {
  return event.event_type || event.type || "EVENT";
}

function formatPayload(payload) {
  if (!payload || Object.keys(payload).length === 0) return "";
  return JSON.stringify(payload, null, 2);
}
</script>

<template>
  <section class="timeline">
    <header>
      <h2>Event Replay<br /><span>事件回放</span></h2>
      <p>{{ events.length }} events / {{ events.length }} 条事件</p>
    </header>

    <div v-if="!events.length" class="empty">
      No events yet.<br />暂无事件。
    </div>

    <ol v-else class="event-list">
      <li v-for="(event, index) in events" :key="`${event.event_type}-${event.timestamp}-${index}`">
        <span class="index">{{ index + 1 }}</span>
        <div>
          <strong>{{ eventTitle(event) }}</strong>
          <small>{{ event.timestamp }}</small>
          <pre v-if="formatPayload(event.payload)">{{ formatPayload(event.payload) }}</pre>
        </div>
      </li>
    </ol>
  </section>
</template>

<style scoped>
* { box-sizing: border-box; }
.timeline { margin-top: 18px; padding: 20px; border: 1px solid #dce3ed; border-radius: 16px; background: #fff; }
header { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; margin-bottom: 14px; }
h2 { margin: 0; color: #172033; font-size: 22px; line-height: 1.25; }
h2 span { color: #526174; font-size: .72em; }
p, small { margin: 0; color: #667085; }
.empty { padding: 18px; border: 1px dashed #cdd5e1; border-radius: 12px; color: #667085; text-align: center; }
.event-list { display: grid; gap: 10px; padding: 0; margin: 0; list-style: none; }
li { display: grid; grid-template-columns: 34px 1fr; gap: 12px; padding: 12px; border: 1px solid #e1e7f0; border-radius: 12px; background: #fbfcfe; }
.index { display: grid; place-items: center; width: 30px; height: 30px; border-radius: 999px; background: #edf3ff; color: #1d4ed8; font-weight: 800; }
strong { display: block; margin-bottom: 4px; color: #172033; }
pre { margin: 10px 0 0; padding: 10px; overflow: auto; border-radius: 8px; background: #101828; color: #e5e7eb; font-size: 12px; line-height: 1.45; }
</style>
