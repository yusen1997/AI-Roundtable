<script setup>
import { onMounted, ref } from "vue";
import { RouterLink, RouterView, useRouter } from "vue-router";
import PasswordGate from "./components/PasswordGate.vue";
import UserNav from "./components/UserNav.vue";
import { apiFetch, clearAuthToken, getAuthToken, setAuthToken } from "./utils/api.js";

const ACCESS_STORAGE_KEY = "ai_roundtable_access";
const router = useRouter();
const passwordVerified = ref(false);
const authChecked = ref(false);
const currentUser = ref(null);
const models = ref([]);
const isLoadingModels = ref(false);
const shellError = ref("");

async function loadModels() {
  isLoadingModels.value = true;
  shellError.value = "";
  try {
    const response = await apiFetch("/api/models");
    if (!response.ok) throw new Error(`Failed to load models: ${response.status}`);
    models.value = await response.json();
  } catch (error) {
    shellError.value = error instanceof Error ? error.message : "Failed to load available models.";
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
  passwordVerified.value = window.localStorage.getItem(ACCESS_STORAGE_KEY) === "true";
  window.resetAIRoundtableAccess = () => {
    window.localStorage.removeItem(ACCESS_STORAGE_KEY);
    passwordVerified.value = false;
  };
  if (passwordVerified.value) {
    if (await restoreCurrentUser()) await loadModels();
  }
});
</script>

<template>
  <PasswordGate v-if="!passwordVerified" @verified="handlePasswordVerified" />

  <main v-else-if="!authChecked" class="auth-loading">
    Checking account... / 正在检查登录状态……
  </main>

  <template v-else>
    <header v-if="currentUser" class="app-header">
      <RouterLink class="brand" to="/">AI Roundtable</RouterLink>
      <nav class="main-nav">
        <RouterLink to="/discussion">Discussion / 讨论</RouterLink>
        <RouterLink to="/chatroom">ChatRoom / 聊天室</RouterLink>
        <RouterLink to="/simulation">Simulation / 模拟</RouterLink>
      </nav>
      <UserNav :user="currentUser" @account="router.push('/account')" />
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
@media (max-width: 760px) { .app-header { flex-wrap: wrap; } .main-nav { order: 3; flex-basis: 100%; } }
</style>
