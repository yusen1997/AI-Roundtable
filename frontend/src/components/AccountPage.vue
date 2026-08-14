<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { apiRequest } from "../utils/api.js";

const props = defineProps({
  user: { type: Object, required: true },
  models: { type: Array, default: () => [] },
});
defineEmits(["back", "logout"]);

const providers = computed(() => props.models.map((model) => ({
  id: model.id,
  name: model.name,
  provider: model.provider,
  requiresUserKey: Boolean(model.requires_user_api_key),
})));
const inputs = reactive({});
const savedKeys = ref({});
const busyProvider = ref("");
const errorMessage = ref("");
const statusMessage = ref("");

watch(
  providers,
  (value) => {
    for (const provider of value) {
      if (!(provider.id in inputs)) inputs[provider.id] = "";
    }
  },
  { immediate: true },
);

async function loadKeys() {
  errorMessage.value = "";
  try {
    const keys = await apiRequest("/api/api-keys");
    savedKeys.value = Object.fromEntries(keys.map((key) => [key.provider, key]));
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to load API keys.";
  }
}

async function saveKey(provider) {
  const apiKey = (inputs[provider] || "").trim();
  if (!apiKey) {
    errorMessage.value = "Enter an API key before saving.\n保存前请输入 API Key。";
    return;
  }
  busyProvider.value = provider;
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    await apiRequest("/api/api-keys", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider, api_key: apiKey }),
    });
    inputs[provider] = "";
    statusMessage.value = "API key saved.\nAPI Key 已保存。";
    await loadKeys();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to save API key.";
  } finally {
    busyProvider.value = "";
  }
}

async function removeKey(provider) {
  busyProvider.value = provider;
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    await apiRequest(`/api/api-keys/${provider}`, { method: "DELETE" });
    statusMessage.value = "API key deleted.\nAPI Key 已删除。";
    await loadKeys();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to delete API key.";
  } finally {
    busyProvider.value = "";
  }
}

onMounted(loadKeys);
</script>

<template>
  <main class="account-page">
    <section class="account-card">
      <button class="back" @click="$emit('back')">Back / 返回</button>
      <span class="eyebrow">ACCOUNT / 账户</span>
      <h1>{{ user.username }}</h1>
      <dl>
        <div><dt>User ID / 用户 ID</dt><dd>{{ user.id }}</dd></div>
        <div v-if="user.email"><dt>Email / 邮箱</dt><dd>{{ user.email }}</dd></div>
      </dl>

      <section class="keys-section">
        <header>
          <h2>AI Provider API Keys</h2>
          <p>AI 服务商 API Key</p>
        </header>
        <p class="security-note">
          Keys are encrypted and never displayed in full.<br />
          Key 会加密保存，页面不会显示完整内容。
        </p>

        <article v-for="provider in providers" :key="provider.id" class="provider-row">
          <div class="provider-heading">
            <div>
              <strong>{{ provider.name }}</strong>
              <small>Provider: {{ provider.provider }}</small>
              <small>
                {{ provider.requiresUserKey ? "User API key recommended / 建议配置用户 API Key" : "Server fallback available / 可使用服务器默认 Key" }}
              </small>
            </div>
            <span v-if="savedKeys[provider.id]">{{ savedKeys[provider.id].masked_key }}</span>
            <span v-else>Not configured / 未配置</span>
          </div>
          <div class="key-controls">
            <input
              v-model="inputs[provider.id]"
              type="password"
              autocomplete="off"
              :placeholder="`Enter ${provider.name} API Key`"
              @keyup.enter="saveKey(provider.id)"
            />
            <button :disabled="busyProvider === provider.id" @click="saveKey(provider.id)">
              Save / 保存
            </button>
            <button
              v-if="savedKeys[provider.id]"
              class="delete"
              :disabled="busyProvider === provider.id"
              @click="removeKey(provider.id)"
            >
              Delete / 删除
            </button>
          </div>
        </article>

        <p v-if="errorMessage" class="message error" role="alert">{{ errorMessage }}</p>
        <p v-if="statusMessage" class="message success">{{ statusMessage }}</p>
      </section>

      <button class="logout" @click="$emit('logout')">Logout / 退出登录</button>
    </section>
  </main>
</template>

<style scoped>
* { box-sizing: border-box; }
.account-page { min-height: 100vh; display: grid; place-items: center; padding: 72px 24px 32px; background: #f3f5f8; color: #172033; font-family: Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.account-card { width: min(100%, 760px); padding: 32px; border: 1px solid #dce3ed; border-radius: 18px; background: #fff; box-shadow: 0 14px 40px rgb(25 45 75 / 7%); }
.back { margin-bottom: 25px; padding: 0; border: 0; background: transparent; color: #1d4ed8; cursor: pointer; }
.eyebrow { color: #2563eb; font-size: 11px; font-weight: 800; letter-spacing: .15em; }
h1 { margin: 8px 0 24px; }
dl { display: grid; gap: 10px; }
dl div { display: flex; justify-content: space-between; padding: 12px; border-radius: 9px; background: #f5f7fa; }
dt { color: #667085; }
dd { margin: 0; font-weight: 700; }
.keys-section { margin-top: 28px; padding-top: 26px; border-top: 1px solid #e5e9f0; }
.keys-section header h2 { margin: 0; font-size: 21px; }
.keys-section header p, .security-note { margin: 5px 0 18px; color: #667085; font-size: 13px; line-height: 1.55; }
.provider-row { padding: 16px 0; border-top: 1px solid #edf0f4; }
.provider-heading { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 9px; }
.provider-heading div { display: grid; gap: 3px; }
.provider-heading small { color: #667085; font-size: 12px; }
.provider-heading span { color: #667085; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px; }
.key-controls { display: flex; gap: 8px; }
input { min-width: 0; flex: 1; padding: 10px 11px; border: 1px solid #bbc4d0; border-radius: 8px; font: inherit; }
.key-controls button { padding: 10px 13px; border: 1px solid #2563eb; border-radius: 8px; background: #2563eb; color: #fff; cursor: pointer; font-weight: 700; }
.key-controls .delete { border-color: #f0b4ae; background: #fff; color: #b42318; }
button:disabled { opacity: .55; cursor: not-allowed; }
.message { padding: 10px 12px; border-radius: 8px; white-space: pre-line; }
.error { background: #fef2f2; color: #b42318; }
.success { background: #ecfdf3; color: #067647; }
.logout { width: 100%; margin-top: 28px; padding: 11px; border: 1px solid #f0b4ae; border-radius: 9px; background: #fff; color: #b42318; cursor: pointer; font-weight: 700; }
@media (max-width: 640px) { .key-controls { flex-wrap: wrap; } .key-controls input { flex-basis: 100%; } }
</style>
