<script setup>
import { onMounted, onUnmounted, ref } from "vue";
import { RouterLink, RouterView, useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import PasswordGate from "./components/PasswordGate.vue";
import UserNav from "./components/UserNav.vue";
import { apiFetch, clearAuthToken, getAuthToken, setAuthToken } from "./utils/api.js";
import { detectInitialLocale, setLocale } from "./i18n.js";

const ACCESS_STORAGE_KEY = "ai_roundtable_access";
const router = useRouter();
const { t, locale } = useI18n();
const passwordVerified = ref(false);
const authChecked = ref(false);
const currentUser = ref(null);
const models = ref([]);
const isLoadingModels = ref(false);
const shellError = ref("");
const runtimeError = ref(null);
const isDev = import.meta.env.DEV;

function handleFrontendError(event) {
  runtimeError.value = event.detail || window.__frontend_error || null;
}

async function loadModels() {
  isLoadingModels.value = true;
  shellError.value = "";
  try {
    const response = await apiFetch("/api/models");
    if (!response.ok) throw new Error(`${t("mode.loadingModels")} (${response.status})`);
    models.value = await response.json();
  } catch (error) {
    shellError.value = error instanceof Error ? error.message : t("mode.loadingModels");
  } finally {
    isLoadingModels.value = false;
  }
}

async function restoreCurrentUser() {
  authChecked.value = false;
  const token = getAuthToken();
  if (!token) {
    currentUser.value = null;
    authChecked.value = true;
    return false;
  }
  try {
    const response = await apiFetch("/api/auth/me");
    if (!response.ok) throw new Error("Invalid session");
    currentUser.value = await response.json();
    return true;
  } catch {
    clearAuthToken();
    currentUser.value = null;
    return false;
  } finally {
    authChecked.value = true;
  }
}

async function handleAuthenticated(token) {
  setAuthToken(token);
  if (await restoreCurrentUser()) {
    if (models.value.length === 0) await loadModels();
  }
}

function logout() {
  clearAuthToken();
  currentUser.value = null;
  router.push("/login");
}

async function handlePasswordVerified() {
  window.localStorage.setItem(ACCESS_STORAGE_KEY, "true");
  passwordVerified.value = true;
  if (await restoreCurrentUser()) await loadModels();
}

onMounted(async () => {
  runtimeError.value = window.__frontend_error || null;
  window.addEventListener("frontend-error", handleFrontendError);

  setLocale(detectInitialLocale());
  passwordVerified.value = window.localStorage.getItem(ACCESS_STORAGE_KEY) === "true";
  window.resetAIRoundtableAccess = () => {
    window.localStorage.removeItem(ACCESS_STORAGE_KEY);
    passwordVerified.value = false;
  };
  if (passwordVerified.value) {
    if (await restoreCurrentUser()) await loadModels();
  }
});

onUnmounted(() => {
  window.removeEventListener("frontend-error", handleFrontendError);
});
</script>

<template>
  <section v-if="isDev && runtimeError" class="runtime-debug-panel">
    <strong>Frontend runtime error</strong>
    <button type="button" @click="runtimeError = null">×</button>
    <dl>
      <div><dt>Message</dt><dd>{{ runtimeError.message }}</dd></div>
      <div><dt>Component</dt><dd>{{ runtimeError.component || "-" }}</dd></div>
      <div><dt>Info</dt><dd>{{ runtimeError.info || "-" }}</dd></div>
    </dl>
    <pre>{{ runtimeError.stack || "No stack" }}</pre>
  </section>

  <PasswordGate v-if="!passwordVerified" @verified="handlePasswordVerified" />

  <main v-else-if="!authChecked" class="auth-loading">
    {{ t("common.checkingAccount") }}
  </main>

  <template v-else>
    <header v-if="currentUser" class="app-header">
      <RouterLink class="brand" to="/">{{ t("common.appName") }}</RouterLink>
      <nav class="main-nav">
        <RouterLink to="/discussion">{{ t("nav.discussion") }}</RouterLink>
        <RouterLink to="/chatroom">{{ t("nav.chatroom") }}</RouterLink>
        <RouterLink to="/simulation">{{ t("nav.simulation") }}</RouterLink>
      </nav>
      <UserNav :user="currentUser" :locale="locale" @account="router.push('/account')" @switch-language="setLocale" />
    </header>

    <p v-if="shellError" class="shell-error">{{ shellError }}</p>

    <RouterView v-slot="{ Component }">
      <component
        :is="Component"
        :user="currentUser"
        :models="models"
        :loading-models="isLoadingModels"
        @authenticated="handleAuthenticated"
        @logout="logout"
        @models-updated="loadModels"
      />
    </RouterView>
  </template>
</template>

<style scoped>
* { box-sizing: border-box; }
.auth-loading { min-height: 100vh; display: grid; place-items: center; background: #f3f5f8; color: #667085; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.app-header { position: sticky; top: 0; z-index: 30; display: flex; align-items: center; gap: 18px; min-height: 58px; padding: 10px 18px; border-bottom: 1px solid #dce3ed; background: rgb(255 255 255 / 92%); backdrop-filter: blur(10px); font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.brand { color: #1d4ed8; font-weight: 900; text-decoration: none; }
.main-nav { display: flex; gap: 10px; flex: 1; }
.main-nav a { padding: 7px 10px; border-radius: 999px; color: #475467; text-decoration: none; font-size: 13px; font-weight: 750; }
.main-nav a.router-link-active { background: #edf3ff; color: #1d4ed8; }
.shell-error { margin: 0; padding: 10px 18px; background: #fff5f5; color: #b42318; white-space: pre-line; }
.runtime-debug-panel {
  position: fixed;
  right: 14px;
  bottom: 14px;
  z-index: 9999;
  width: min(560px, calc(100vw - 28px));
  max-height: 70vh;
  overflow: auto;
  padding: 14px;
  border: 1px solid #fca5a5;
  border-radius: 12px;
  background: #7f1d1d;
  color: #fff;
  box-shadow: 0 20px 60px rgb(0 0 0 / 25%);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}
.runtime-debug-panel button { position: absolute; top: 8px; right: 10px; border: 0; background: transparent; color: #fff; font-size: 20px; cursor: pointer; }
.runtime-debug-panel strong { display: block; margin-right: 28px; margin-bottom: 10px; font-size: 13px; }
.runtime-debug-panel dl { display: grid; gap: 6px; margin: 0 0 10px; }
.runtime-debug-panel div { display: grid; grid-template-columns: 86px 1fr; gap: 8px; }
.runtime-debug-panel dt { color: #fecaca; }
.runtime-debug-panel dd { margin: 0; overflow-wrap: anywhere; }
.runtime-debug-panel pre { max-height: 260px; margin: 0; padding: 10px; overflow: auto; border-radius: 8px; background: rgb(0 0 0 / 25%); white-space: pre-wrap; }
@media (max-width: 760px) { .app-header { flex-wrap: wrap; } .main-nav { order: 3; flex-basis: 100%; } }
</style>
