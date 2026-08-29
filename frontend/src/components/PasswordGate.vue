<script setup>
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { APP_PASSWORD } from "../config.js";

const emit = defineEmits(["verified"]);
const { t } = useI18n();
const password = ref("");
const hasError = ref(false);

function verifyPassword() {
  if (password.value === APP_PASSWORD) {
    hasError.value = false;
    emit("verified");
    return;
  }

  hasError.value = true;
  password.value = "";
}
</script>

<template>
  <main class="gate-page">
    <form class="gate-card" @submit.prevent="verifyPassword">
      <header>
        <h1>{{ t("common.appName") }}</h1>
        <p>{{ t("auth.accessTitle") }}</p>
      </header>

      <label for="access-password">{{ t("auth.accessPassword") }}</label>
      <input
        id="access-password"
        v-model="password"
        type="password"
        autocomplete="current-password"
        autofocus
        :placeholder="t('auth.accessPlaceholder')"
        :aria-invalid="hasError"
        @input="hasError = false"
      />
      <p v-if="hasError" class="gate-error" role="alert">{{ t("auth.incorrectPassword") }}</p>

      <button type="submit">{{ t("auth.enter") }}</button>
    </form>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.gate-page { display: grid; min-height: 100vh; place-items: center; padding: 24px; background: #f3f5f8; color: #172033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.gate-card { width: min(100%, 420px); padding: 36px; border: 1px solid #dce1e8; border-radius: 16px; background: #fff; box-shadow: 0 12px 36px rgb(20 34 55 / 8%); }
header { margin-bottom: 28px; text-align: center; }
h1 { margin: 0 0 10px; color: #101828; font-size: 32px; line-height: 1.1; }
header p { margin: 0; color: #3567cf; font-weight: 700; line-height: 1.5; }
header span, label span { color: #667085; }
label { display: block; margin-bottom: 9px; color: #344054; font-size: 14px; font-weight: 700; line-height: 1.4; }
input { width: 100%; padding: 12px; border: 1px solid #bbc4d0; border-radius: 9px; background: #fff; color: #172033; font: inherit; }
input:focus { border-color: #2563eb; outline: 3px solid rgb(37 99 235 / 12%); }
input[aria-invalid="true"] { border-color: #d92d20; }
.gate-error { margin: 9px 0 0; color: #b42318; font-size: 13px; }
button { width: 100%; margin-top: 20px; padding: 12px 20px; border: 0; border-radius: 9px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }
button:hover { background: #1d4ed8; }
@media (max-width: 480px) { .gate-card { padding: 28px 22px; } }
</style>
