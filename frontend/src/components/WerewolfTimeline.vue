<script setup>
import { useI18n } from "vue-i18n";
import { safeText } from "../utils/i18nSafe.js";
defineProps({
  events: { type: Array, default: () => [] },
});
const { t } = useI18n();

function eventTitle(event) {
  return safeText(event.event_type || event.type) || "EVENT";
}

function formatPayload(payload) {
  if (!payload || Object.keys(payload).length === 0) return "";
  return JSON.stringify(localizedPayload(payload), null, 2);
}

function roleLabel(roleId) {
  const key = {
    hidden: "werewolf.hidden",
    werewolf: "werewolf.werewolf",
    wolf: "werewolf.werewolf",
    seer: "werewolf.seer",
    witch: "werewolf.witch",
    hunter: "werewolf.hunter",
    villager: "werewolf.villager",
  }[String(roleId || "").toLowerCase()];
  return key ? t(key) : roleId;
}

function localizedPayload(payload) {
  if (Array.isArray(payload)) return payload.map(localizedPayload);
  if (!payload || typeof payload !== "object") return payload;
  return Object.fromEntries(Object.entries(payload).map(([key, value]) => {
    if (["role", "role_id", "target_role"].includes(key)) return [key, roleLabel(value)];
    return [key, localizedPayload(value)];
  }));
}
</script>

<template>
  <section class="timeline">
    <header>
      <h2>{{ t("werewolf.eventReplay") }}</h2>
      <p>{{ t("werewolf.eventCount", { count: events.length }) }}</p>
    </header>

    <div v-if="!events.length" class="empty">
      {{ t("werewolf.noEvents") }}
    </div>

    <ol v-else class="event-list">
      <li v-for="(event, index) in events" :key="`${event.event_type}-${event.timestamp}-${index}`">
        <span class="index">{{ index + 1 }}</span>
        <div>
          <strong>{{ eventTitle(event) }}</strong>
          <small>{{ safeText(event.timestamp) }}</small>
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
