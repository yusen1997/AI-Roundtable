<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { apiRequest } from "../utils/api.js";
import ModelIcon from "./ModelIcon.vue";

const props = defineProps({
  user: { type: Object, required: true },
  models: { type: Array, default: () => [] },
});
const emit = defineEmits(["back", "logout", "models-updated"]);
const { t } = useI18n();

const providers = computed(() => props.models.map((model) => ({
  id: model.id,
  name: model.name,
  provider: model.provider,
  requiresUserKey: Boolean(model.requires_user_api_key),
})));
const inputs = reactive({});
const savedKeys = ref({});
const busyProvider = ref("");
const customModels = ref([]);
const customBusy = ref("");
const memories = ref([]);
const memoryBusy = ref("");
const showCustomForm = ref(false);
const editingCustomId = ref(null);
const errorMessage = ref("");
const statusMessage = ref("");
const customForm = reactive(defaultCustomForm());
const memoryForm = reactive({
  agent_name: "global",
  memory_type: "preference",
  content: "",
});

const memoryAgentOptions = computed(() => [
  { id: "global", name: t("account.allAgents") },
  ...providers.value.map((provider) => ({ id: provider.name, name: provider.name })),
]);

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
    errorMessage.value = error instanceof Error ? error.message : t("account.loadKeysFailed");
  }
}

function defaultCustomForm() {
  return {
    display_name: "",
    base_url: "",
    model_id: "",
    api_key: "",
    no_api_key_required: false,
    icon_type: "initial",
    icon_value: "",
    description: "",
    supports_streaming: true,
    temperature_mode: "configurable",
    temperature_value: 0.7,
    token_parameter: "max_tokens",
    supports_system_prompt: true,
    is_enabled: true,
  };
}

function resetCustomForm() {
  Object.assign(customForm, defaultCustomForm());
  editingCustomId.value = null;
  showCustomForm.value = false;
}

async function loadCustomModels() {
  try {
    customModels.value = await apiRequest("/api/custom-models");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.loadCustomModelsFailed");
  }
}

async function loadMemories() {
  try {
    memories.value = await apiRequest("/api/memory");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.loadMemoriesFailed");
  }
}

async function saveKey(provider) {
  const apiKey = (inputs[provider] || "").trim();
  if (!apiKey) {
    errorMessage.value = t("account.enterApiKey");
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
    statusMessage.value = t("account.keySaved");
    await loadKeys();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.saveKeyFailed");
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
    statusMessage.value = t("account.keyDeleted");
    await loadKeys();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.deleteKeyFailed");
  } finally {
    busyProvider.value = "";
  }
}

function customPayload(includeEmptyApiKey = false) {
  const payload = {
    display_name: customForm.display_name,
    provider_type: "openai_compatible",
    base_url: customForm.base_url,
    model_id: customForm.model_id,
    description: customForm.description,
    icon_type: customForm.icon_type,
    icon_value: customForm.icon_value,
    supports_streaming: customForm.supports_streaming,
    temperature_mode: customForm.temperature_mode,
    temperature_value: Number(customForm.temperature_value || 0.7),
    token_parameter: customForm.token_parameter,
    supports_system_prompt: customForm.supports_system_prompt,
    is_enabled: customForm.is_enabled,
    no_api_key_required: customForm.no_api_key_required,
  };
  if (includeEmptyApiKey || customForm.api_key.trim()) payload.api_key = customForm.api_key.trim();
  return payload;
}

function editCustomModel(model) {
  Object.assign(customForm, {
    display_name: model.display_name,
    base_url: model.base_url,
    model_id: model.model_id,
    api_key: "",
    no_api_key_required: !model.has_api_key,
    icon_type: model.icon_type || "initial",
    icon_value: model.icon_value || "",
    description: model.description || "",
    supports_streaming: model.capabilities?.supports_streaming ?? true,
    temperature_mode: model.capabilities?.temperature?.mode === "unsupported"
      ? "omit"
      : model.capabilities?.temperature?.mode === "fixed" ? "fixed" : "configurable",
    temperature_value: model.capabilities?.temperature?.value
      ?? model.capabilities?.temperature?.default
      ?? 0.7,
    token_parameter: model.capabilities?.token_parameter || "max_tokens",
    supports_system_prompt: model.capabilities?.supports_system_prompt ?? true,
    is_enabled: model.is_enabled,
  });
  editingCustomId.value = model.id;
  showCustomForm.value = true;
}

async function saveCustomModel() {
  customBusy.value = "save";
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    if (editingCustomId.value) {
      await apiRequest(`/api/custom-models/${editingCustomId.value}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(customPayload(false)),
      });
      statusMessage.value = t("account.customModelUpdated");
    } else {
      await apiRequest("/api/custom-models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(customPayload(true)),
      });
      statusMessage.value = t("account.customModelSaved");
    }
    resetCustomForm();
    await loadCustomModels();
    emit("models-updated");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.saveCustomModelFailed");
  } finally {
    customBusy.value = "";
  }
}

async function testCustomModel(model = null) {
  customBusy.value = `test-${model?.id || "form"}`;
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    const result = model
      ? await apiRequest(`/api/custom-models/${model.id}/test`, { method: "POST" })
      : await apiRequest("/api/custom-models/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(customPayload(true)),
        });
    if (result.success) {
      statusMessage.value = t("account.connectionPassed");
    } else {
      errorMessage.value = `${result.message}${result.technical_detail ? `\n${result.technical_detail}` : ""}`;
    }
    await loadCustomModels();
    emit("models-updated");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.connectionFailed");
  } finally {
    customBusy.value = "";
  }
}

async function deleteCustomModel(model) {
  if (!window.confirm(t("account.deleteCustomConfirm", { name: model.display_name }))) return;
  customBusy.value = `delete-${model.id}`;
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    await apiRequest(`/api/custom-models/${model.id}`, { method: "DELETE" });
    statusMessage.value = t("account.customModelDeleted");
    await loadCustomModels();
    emit("models-updated");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.deleteCustomModelFailed");
  } finally {
    customBusy.value = "";
  }
}

async function saveMemory() {
  const content = memoryForm.content.trim();
  if (!content) {
    errorMessage.value = t("account.enterMemory");
    return;
  }
  memoryBusy.value = "save";
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    await apiRequest("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        agent_name: memoryForm.agent_name,
        memory_type: memoryForm.memory_type,
        content,
      }),
    });
    memoryForm.content = "";
    statusMessage.value = t("account.memorySaved");
    await loadMemories();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.saveMemoryFailed");
  } finally {
    memoryBusy.value = "";
  }
}

async function deleteMemory(memory) {
  memoryBusy.value = `delete-${memory.id}`;
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    await apiRequest(`/api/memory/${memory.id}`, { method: "DELETE" });
    statusMessage.value = t("account.memoryDeleted");
    await loadMemories();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : t("account.deleteMemoryFailed");
  } finally {
    memoryBusy.value = "";
  }
}

onMounted(async () => {
  await Promise.all([loadKeys(), loadCustomModels(), loadMemories()]);
});
</script>

<template>
  <main class="account-page">
    <section class="account-card">
      <button class="back" @click="$emit('back')">{{ t("common.back") }}</button>
      <span class="eyebrow">{{ t("account.account") }}</span>
      <h1>{{ user.username }}</h1>
      <dl>
        <div><dt>{{ t("account.userId") }}</dt><dd>{{ user.id }}</dd></div>
        <div v-if="user.email"><dt>{{ t("account.email") }}</dt><dd>{{ user.email }}</dd></div>
      </dl>

      <section class="keys-section">
        <header>
          <h2>{{ t("account.apiKeys") }}</h2>
          <p>{{ t("account.apiKeysSubtitle") }}</p>
        </header>
        <p class="security-note">
          {{ t("account.securityNote") }}
        </p>

        <article v-for="provider in providers" :key="provider.id" class="provider-row">
          <div class="provider-heading">
            <div class="provider-title">
              <ModelIcon :model-id="provider.id" :name="provider.name" :size="32" />
              <div>
                <strong>{{ provider.name }}</strong>
              <small>{{ t("common.provider") }}: {{ provider.provider }}</small>
              <small>
                {{ provider.requiresUserKey ? t("account.userKeyRecommended") : t("account.serverFallbackAvailable") }}
              </small>
              </div>
            </div>
            <span v-if="savedKeys[provider.id]">{{ savedKeys[provider.id].masked_key }}</span>
            <span v-else>{{ t("common.notConfigured") }}</span>
          </div>
          <div class="key-controls">
            <input
              v-model="inputs[provider.id]"
              type="password"
              autocomplete="off"
              :placeholder="t('account.apiKeyPlaceholder', { provider: provider.name })"
              @keyup.enter="saveKey(provider.id)"
            />
            <button :disabled="busyProvider === provider.id" @click="saveKey(provider.id)">
              {{ t("common.save") }}
            </button>
            <button
              v-if="savedKeys[provider.id]"
              class="delete"
              :disabled="busyProvider === provider.id"
              @click="removeKey(provider.id)"
            >
              {{ t("common.delete") }}
            </button>
          </div>
        </article>

        <p v-if="errorMessage" class="message error" role="alert">{{ errorMessage }}</p>
        <p v-if="statusMessage" class="message success">{{ statusMessage }}</p>
      </section>

      <section class="memory-section">
        <header>
          <h2>{{ t("account.memoryManagement") }}</h2>
          <p>{{ t("account.memorySubtitle") }}</p>
        </header>

        <form class="memory-form" @submit.prevent="saveMemory">
          <label>
            {{ t("account.agent") }}
            <select v-model="memoryForm.agent_name">
              <option v-for="option in memoryAgentOptions" :key="option.id" :value="option.id">
                {{ option.name }}
              </option>
            </select>
          </label>
          <label>
            {{ t("account.type") }}
            <select v-model="memoryForm.memory_type">
              <option value="preference">{{ t("account.preference") }}</option>
              <option value="project">{{ t("account.project") }}</option>
              <option value="instruction">{{ t("account.instruction") }}</option>
              <option value="fact">{{ t("account.fact") }}</option>
            </select>
          </label>
          <label class="memory-content">
            {{ t("account.memory") }}
            <textarea
              v-model="memoryForm.content"
              maxlength="1000"
              :placeholder="t('account.memoryPlaceholder')"
            />
          </label>
          <button type="submit" :disabled="memoryBusy === 'save'">{{ t("account.saveMemory") }}</button>
        </form>

        <div class="memory-list">
          <article v-for="memory in memories" :key="memory.id" class="memory-card">
            <div>
              <strong>{{ memory.agent_name }}</strong>
              <small>{{ memory.memory_type }}</small>
            </div>
            <p>{{ memory.content }}</p>
            <button
              type="button"
              class="delete"
              :disabled="memoryBusy === `delete-${memory.id}`"
              @click="deleteMemory(memory)"
            >
              {{ t("common.delete") }}
            </button>
          </article>
          <p v-if="!memories.length" class="empty-custom">{{ t("account.noMemories") }}</p>
        </div>
      </section>

      <section class="custom-section">
        <header class="custom-header">
          <div>
            <h2>{{ t("account.myModels") }}</h2>
            <p>{{ t("account.myModelsSubtitle") }}</p>
          </div>
          <button type="button" @click="showCustomForm = !showCustomForm">
            {{ showCustomForm ? t("common.close") : t("account.addCustomModel") }}
          </button>
        </header>

        <form v-if="showCustomForm" class="custom-form" @submit.prevent="saveCustomModel">
          <h3>{{ editingCustomId ? t("account.editCustomModel") : t("account.addCustomModelTitle") }}</h3>
          <label>{{ t("account.modelName") }} *<input v-model="customForm.display_name" required placeholder="My Llama" /></label>
          <label>{{ t("account.protocol") }}<select disabled><option>OpenAI Compatible</option></select></label>
          <label>{{ t("common.baseUrl") }} *<input v-model="customForm.base_url" required placeholder="https://api.example.com/v1" /></label>
          <label>{{ t("common.modelId") }} *<input v-model="customForm.model_id" required placeholder="llama-3.1-70b" /></label>
          <label>
            {{ t("common.apiKey") }} {{ editingCustomId ? `(${t("account.retainKey")})` : "*" }}
            <input v-model="customForm.api_key" :required="!editingCustomId && !customForm.no_api_key_required" type="password" autocomplete="off" placeholder="sk-..." />
          </label>
          <label class="check"><input v-model="customForm.no_api_key_required" type="checkbox" /> {{ t("account.noApiKeyRequired") }}</label>
          <label>{{ t("common.description") }}<textarea v-model="customForm.description" :placeholder="t('common.description')" /></label>
          <label>{{ t("account.iconEmoji") }}<input v-model="customForm.icon_value" maxlength="4" placeholder="🤖" @input="customForm.icon_type = customForm.icon_value ? 'emoji' : 'initial'" /></label>

          <details class="advanced-custom">
            <summary>{{ t("participant.advancedSettings") }}</summary>
            <label class="check"><input v-model="customForm.supports_streaming" type="checkbox" /> {{ t("account.supportsStreaming") }}</label>
            <label class="check"><input v-model="customForm.supports_system_prompt" type="checkbox" /> {{ t("account.supportsSystemPrompt") }}</label>
            <label>{{ t("account.temperatureMode") }}<select v-model="customForm.temperature_mode"><option value="configurable">{{ t("account.configurable") }}</option><option value="fixed">{{ t("account.fixed") }}</option><option value="omit">{{ t("account.omit") }}</option></select></label>
            <label>{{ t("account.defaultTemperature") }}<input v-model.number="customForm.temperature_value" type="number" min="0" max="2" step="0.1" /></label>
            <label>{{ t("account.tokenParameter") }}<select v-model="customForm.token_parameter"><option value="max_tokens">max_tokens</option><option value="max_completion_tokens">max_completion_tokens</option><option value="omit">{{ t("account.omit") }}</option></select></label>
          </details>

          <div class="custom-actions">
            <button type="button" :disabled="customBusy" @click="testCustomModel()">{{ t("account.testConnection") }}</button>
            <button type="submit" :disabled="customBusy">{{ editingCustomId ? t("account.saveChanges") : t("account.saveModel") }}</button>
            <button type="button" class="delete" @click="resetCustomForm">{{ t("common.cancel") }}</button>
          </div>
        </form>

        <div class="custom-list">
          <article v-for="model in customModels" :key="model.id" class="custom-card">
            <div class="custom-title">
              <span class="custom-avatar">{{ model.icon_type === "emoji" && model.icon_value ? model.icon_value : model.display_name.charAt(0).toUpperCase() }}</span>
              <div>
                <strong>{{ model.display_name }} <em>{{ t("common.custom") }}</em></strong>
                <small>OpenAI Compatible · {{ model.model_id }}</small>
              </div>
            </div>
            <p>{{ model.description || t("common.noDescription") }}</p>
            <dl>
              <div><dt>{{ t("common.endpoint") }}</dt><dd>{{ model.base_url }}</dd></div>
              <div><dt>{{ t("common.key") }}</dt><dd>{{ model.masked_key || t("common.noKey") }}</dd></div>
              <div><dt>{{ t("common.status") }}</dt><dd>{{ model.last_test_status || t("common.untested") }}</dd></div>
            </dl>
            <div class="custom-actions">
              <button type="button" :disabled="customBusy" @click="testCustomModel(model)">{{ t("common.test") }}</button>
              <button type="button" class="secondary" @click="editCustomModel(model)">{{ t("common.edit") }}</button>
              <button type="button" class="delete" :disabled="customBusy" @click="deleteCustomModel(model)">{{ t("common.delete") }}</button>
            </div>
          </article>
          <p v-if="!customModels.length" class="empty-custom">{{ t("account.noCustomModels") }}</p>
        </div>
      </section>

      <button class="logout" @click="$emit('logout')">{{ t("account.logout") }}</button>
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
.custom-section { margin-top: 28px; padding-top: 26px; border-top: 1px solid #e5e9f0; }
.memory-section { margin-top: 28px; padding-top: 26px; border-top: 1px solid #e5e9f0; }
.keys-section header h2 { margin: 0; font-size: 21px; }
.keys-section header p, .security-note, .custom-header p, .memory-section header p { margin: 5px 0 18px; color: #667085; font-size: 13px; line-height: 1.55; }
.memory-section header h2 { margin: 0; font-size: 21px; }
.custom-header { display: flex; justify-content: space-between; gap: 14px; align-items: flex-start; }
.custom-header h2 { margin: 0; font-size: 21px; }
.provider-row { padding: 16px 0; border-top: 1px solid #edf0f4; }
.provider-heading { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 9px; }
.provider-heading div { display: grid; gap: 3px; }
.provider-title { display: flex !important; gap: 10px; align-items: center; }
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
.custom-form { display: grid; gap: 12px; margin: 14px 0 18px; padding: 16px; border: 1px solid #dce3ed; border-radius: 12px; background: #fbfcff; }
.custom-form h3 { margin: 0; }
.custom-form label { display: grid; gap: 6px; color: #475467; font-size: 13px; font-weight: 750; }
.custom-form textarea { min-height: 70px; padding: 10px 11px; border: 1px solid #bbc4d0; border-radius: 8px; font: inherit; resize: vertical; }
.custom-form select { padding: 10px 11px; border: 1px solid #bbc4d0; border-radius: 8px; background: #fff; font: inherit; }
.memory-form { display: grid; grid-template-columns: 1fr 1fr auto; gap: 10px; align-items: end; padding: 16px; border: 1px solid #dce3ed; border-radius: 12px; background: #fbfcff; }
.memory-form label { display: grid; gap: 6px; color: #475467; font-size: 13px; font-weight: 750; }
.memory-form select, .memory-form textarea { padding: 10px 11px; border: 1px solid #bbc4d0; border-radius: 8px; background: #fff; font: inherit; }
.memory-form textarea { min-height: 74px; resize: vertical; }
.memory-form .memory-content { grid-column: 1 / -2; }
.memory-form button { padding: 10px 13px; border: 1px solid #2563eb; border-radius: 8px; background: #2563eb; color: #fff; cursor: pointer; font-weight: 700; }
.memory-list { display: grid; gap: 10px; margin-top: 12px; }
.memory-card { display: grid; grid-template-columns: 1fr auto; gap: 8px 12px; align-items: start; padding: 14px; border: 1px solid #dce3ed; border-radius: 12px; background: #fff; }
.memory-card small { display: block; margin-top: 2px; color: #667085; text-transform: capitalize; }
.memory-card p { grid-column: 1 / -1; margin: 0; color: #344054; white-space: pre-wrap; }
.memory-card .delete { padding: 8px 10px; border: 1px solid #f0b4ae; border-radius: 8px; background: #fff; color: #b42318; cursor: pointer; font-weight: 700; }
.check { display: flex !important; grid-template-columns: auto 1fr; gap: 8px; align-items: center; }
.check input { flex: 0 0 auto; }
.advanced-custom { padding: 10px; border: 1px solid #e1e7f0; border-radius: 10px; background: #fff; }
.advanced-custom summary { cursor: pointer; font-weight: 800; color: #475467; }
.advanced-custom[open] { display: grid; gap: 12px; }
.custom-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.custom-actions button, .custom-header button { padding: 9px 12px; border: 1px solid #2563eb; border-radius: 8px; background: #2563eb; color: #fff; font: inherit; font-weight: 750; cursor: pointer; }
.custom-actions .secondary { background: #fff; color: #1d4ed8; }
.custom-actions .delete { border-color: #f0b4ae; background: #fff; color: #b42318; }
.custom-list { display: grid; gap: 12px; }
.custom-card { display: grid; gap: 10px; padding: 15px; border: 1px solid #dce3ed; border-radius: 12px; background: #fff; }
.custom-title { display: flex; gap: 10px; align-items: center; }
.custom-avatar { display: grid; place-items: center; width: 38px; height: 38px; border-radius: 999px; background: #eef4ff; color: #1d4ed8; font-weight: 900; }
.custom-title small { display: block; margin-top: 2px; color: #667085; }
.custom-title em { margin-left: 4px; padding: 2px 6px; border-radius: 999px; background: #eef2ff; color: #4338ca; font-size: 10px; font-style: normal; }
.custom-card p { margin: 0; color: #667085; font-size: 13px; }
.custom-card dl { display: grid; gap: 6px; margin: 0; }
.custom-card dl div { display: flex; justify-content: space-between; gap: 10px; padding: 8px; border-radius: 8px; background: #f8fafc; }
.custom-card dd { max-width: 70%; overflow-wrap: anywhere; text-align: right; }
.empty-custom { padding: 14px; border: 1px dashed #d0d5dd; border-radius: 10px; color: #667085; text-align: center; }
@media (max-width: 640px) { .key-controls { flex-wrap: wrap; } .key-controls input { flex-basis: 100%; } .memory-form { grid-template-columns: 1fr; } .memory-form .memory-content { grid-column: auto; } }
</style>
