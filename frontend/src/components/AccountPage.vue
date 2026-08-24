<script setup>
import { computed, onMounted, reactive, ref, watch } from "vue";
import { apiRequest } from "../utils/api.js";
import ModelIcon from "./ModelIcon.vue";

const props = defineProps({
  user: { type: Object, required: true },
  models: { type: Array, default: () => [] },
});
const emit = defineEmits(["back", "logout", "models-updated"]);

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
  { id: "global", name: "All Agents / 全部 AI" },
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
    errorMessage.value = error instanceof Error ? error.message : "Failed to load API keys.";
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
    errorMessage.value = error instanceof Error ? error.message : "Failed to load custom models.";
  }
}

async function loadMemories() {
  try {
    memories.value = await apiRequest("/api/memory");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to load memories.";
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
      statusMessage.value = "Custom model updated.\n自定义模型已更新。";
    } else {
      await apiRequest("/api/custom-models", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(customPayload(true)),
      });
      statusMessage.value = "Custom model saved.\n自定义模型已保存。";
    }
    resetCustomForm();
    await loadCustomModels();
    emit("models-updated");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to save custom model.";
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
      statusMessage.value = "Connection test passed.\n连接测试通过。";
    } else {
      errorMessage.value = `${result.message}${result.technical_detail ? `\n${result.technical_detail}` : ""}`;
    }
    await loadCustomModels();
    emit("models-updated");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Connection test failed.";
  } finally {
    customBusy.value = "";
  }
}

async function deleteCustomModel(model) {
  if (!window.confirm(`Delete ${model.display_name}?\n删除 ${model.display_name}？`)) return;
  customBusy.value = `delete-${model.id}`;
  errorMessage.value = "";
  statusMessage.value = "";
  try {
    await apiRequest(`/api/custom-models/${model.id}`, { method: "DELETE" });
    statusMessage.value = "Custom model deleted.\n自定义模型已删除。";
    await loadCustomModels();
    emit("models-updated");
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to delete custom model.";
  } finally {
    customBusy.value = "";
  }
}

async function saveMemory() {
  const content = memoryForm.content.trim();
  if (!content) {
    errorMessage.value = "Enter memory content before saving.\n保存前请输入记忆内容。";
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
    statusMessage.value = "Memory saved.\n记忆已保存。";
    await loadMemories();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to save memory.";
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
    statusMessage.value = "Memory deleted.\n记忆已删除。";
    await loadMemories();
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : "Failed to delete memory.";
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
            <div class="provider-title">
              <ModelIcon :model-id="provider.id" :name="provider.name" :size="32" />
              <div>
                <strong>{{ provider.name }}</strong>
              <small>Provider: {{ provider.provider }}</small>
              <small>
                {{ provider.requiresUserKey ? "User API key recommended / 建议配置用户 API Key" : "Server fallback available / 可使用服务器默认 Key" }}
              </small>
              </div>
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

      <section class="memory-section">
        <header>
          <h2>Memory Management / 记忆管理</h2>
          <p>Manually add short memories that can be injected into future AI calls.<br />手动添加简短记忆，用于之后的 AI 调用上下文。</p>
        </header>

        <form class="memory-form" @submit.prevent="saveMemory">
          <label>
            Agent / AI
            <select v-model="memoryForm.agent_name">
              <option v-for="option in memoryAgentOptions" :key="option.id" :value="option.id">
                {{ option.name }}
              </option>
            </select>
          </label>
          <label>
            Type / 类型
            <select v-model="memoryForm.memory_type">
              <option value="preference">Preference / 偏好</option>
              <option value="project">Project / 项目</option>
              <option value="instruction">Instruction / 指令</option>
              <option value="fact">Fact / 事实</option>
            </select>
          </label>
          <label class="memory-content">
            Memory / 记忆内容
            <textarea
              v-model="memoryForm.content"
              maxlength="1000"
              placeholder="Example: Prefer concise deployment steps. / 例如：部署步骤尽量简洁。"
            />
          </label>
          <button type="submit" :disabled="memoryBusy === 'save'">Save Memory / 保存记忆</button>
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
              Delete / 删除
            </button>
          </article>
          <p v-if="!memories.length" class="empty-custom">No memories yet.<br />还没有记忆。</p>
        </div>
      </section>

      <section class="custom-section">
        <header class="custom-header">
          <div>
            <h2>My Models / 我的模型</h2>
            <p>OpenAI-compatible custom endpoints saved only for your account.<br />只保存在你账号下的 OpenAI 兼容自定义模型。</p>
          </div>
          <button type="button" @click="showCustomForm = !showCustomForm">
            {{ showCustomForm ? "Close / 关闭" : "+ Add Custom Model / 添加自定义模型" }}
          </button>
        </header>

        <form v-if="showCustomForm" class="custom-form" @submit.prevent="saveCustomModel">
          <h3>{{ editingCustomId ? "Edit Custom Model / 编辑自定义模型" : "Add Custom Model / 添加自定义模型" }}</h3>
          <label>Model Name / 模型名称 *<input v-model="customForm.display_name" required placeholder="My Llama" /></label>
          <label>Protocol / 协议<select disabled><option>OpenAI Compatible</option></select></label>
          <label>Base URL *<input v-model="customForm.base_url" required placeholder="https://api.example.com/v1" /></label>
          <label>Model ID *<input v-model="customForm.model_id" required placeholder="llama-3.1-70b" /></label>
          <label>
            API Key {{ editingCustomId ? "/ 留空则保留当前 Key" : "*" }}
            <input v-model="customForm.api_key" :required="!editingCustomId && !customForm.no_api_key_required" type="password" autocomplete="off" placeholder="sk-..." />
          </label>
          <label class="check"><input v-model="customForm.no_api_key_required" type="checkbox" /> No API Key Required / 不需要 API Key</label>
          <label>Description / 描述<textarea v-model="customForm.description" placeholder="Optional description... / 可选描述……" /></label>
          <label>Icon Emoji / 图标 Emoji<input v-model="customForm.icon_value" maxlength="4" placeholder="🤖" @input="customForm.icon_type = customForm.icon_value ? 'emoji' : 'initial'" /></label>

          <details class="advanced-custom">
            <summary>Advanced Settings / 高级设置</summary>
            <label class="check"><input v-model="customForm.supports_streaming" type="checkbox" /> Supports Streaming / 支持流式</label>
            <label class="check"><input v-model="customForm.supports_system_prompt" type="checkbox" /> Supports System Prompt / 支持 system prompt</label>
            <label>Temperature Mode / 温度模式<select v-model="customForm.temperature_mode"><option value="configurable">Configurable / 可配置</option><option value="fixed">Fixed / 固定</option><option value="omit">Omit / 不发送</option></select></label>
            <label>Default Temperature / 默认温度<input v-model.number="customForm.temperature_value" type="number" min="0" max="2" step="0.1" /></label>
            <label>Token Parameter / Token参数<select v-model="customForm.token_parameter"><option value="max_tokens">max_tokens</option><option value="max_completion_tokens">max_completion_tokens</option><option value="omit">omit / 不发送</option></select></label>
          </details>

          <div class="custom-actions">
            <button type="button" :disabled="customBusy" @click="testCustomModel()">Test Connection / 测试连接</button>
            <button type="submit" :disabled="customBusy">{{ editingCustomId ? "Save Changes / 保存修改" : "Save Model / 保存模型" }}</button>
            <button type="button" class="delete" @click="resetCustomForm">Cancel / 取消</button>
          </div>
        </form>

        <div class="custom-list">
          <article v-for="model in customModels" :key="model.id" class="custom-card">
            <div class="custom-title">
              <span class="custom-avatar">{{ model.icon_type === "emoji" && model.icon_value ? model.icon_value : model.display_name.charAt(0).toUpperCase() }}</span>
              <div>
                <strong>{{ model.display_name }} <em>Custom</em></strong>
                <small>OpenAI Compatible · {{ model.model_id }}</small>
              </div>
            </div>
            <p>{{ model.description || "No description / 暂无描述" }}</p>
            <dl>
              <div><dt>Endpoint</dt><dd>{{ model.base_url }}</dd></div>
              <div><dt>Key</dt><dd>{{ model.masked_key || "No key / 无 Key" }}</dd></div>
              <div><dt>Status</dt><dd>{{ model.last_test_status || "untested" }}</dd></div>
            </dl>
            <div class="custom-actions">
              <button type="button" :disabled="customBusy" @click="testCustomModel(model)">Test / 测试</button>
              <button type="button" class="secondary" @click="editCustomModel(model)">Edit / 编辑</button>
              <button type="button" class="delete" :disabled="customBusy" @click="deleteCustomModel(model)">Delete / 删除</button>
            </div>
          </article>
          <p v-if="!customModels.length" class="empty-custom">No custom models yet.<br />还没有自定义模型。</p>
        </div>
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
