import assert from "node:assert/strict";
import test from "node:test";
import {
  filterModels,
  modelSearchText,
  sortModelsByDisplayName,
} from "../src/utils/modelSearch.js";

const models = [
  { id: "deepseek", name: "DeepSeek", provider: "openai-compatible", description: "reasoning model" },
  { id: "kimi", name: "Kimi", provider: "openai-compatible", description: "Moonshot model" },
  { id: "doubao", name: "Doubao", provider: "volcano", description: "Chinese model" },
  { id: "qwen", name: "Qwen", provider: "aliyun", description: "Alibaba model" },
  { id: "openai", name: "ChatGPT", provider: "openai", description: "OpenAI model" },
  { id: "gemini", name: "Gemini", provider: "google", description: "Google model" },
  { id: "claude", name: "Claude", provider: "anthropic", description: "Anthropic model" },
  { id: "glm", name: "GLM-5", provider: "zhipu", description: "Zhipu model" },
  { id: "minimax", name: "MiniMax", provider: "minimax", description: "MiniMax model" },
];

test("model search matches display name, id, provider, and aliases", () => {
  assert.deepEqual(filterModels(models, "deep").map((model) => model.id), ["deepseek"]);
  assert.deepEqual(filterModels(models, "mini").map((model) => model.id), ["minimax"]);
  assert.deepEqual(filterModels(models, "openai").map((model) => model.id), ["openai"]);
  assert.deepEqual(filterModels(models, "chatgpt").map((model) => model.id), ["openai"]);
  assert.deepEqual(filterModels(models, "glm").map((model) => model.id), ["glm"]);
  assert.deepEqual(filterModels(models, "zhipu").map((model) => model.id), ["glm"]);
  assert.deepEqual(filterModels(models, "moonshot").map((model) => model.id), ["kimi"]);
  assert.deepEqual(filterModels(models, "aliyun").map((model) => model.id), ["qwen"]);
  assert.deepEqual(filterModels(models, "volcano").map((model) => model.id), ["doubao"]);
});

test("model search is case-insensitive and preserves model id payloads", () => {
  const result = filterModels(models, "MINIMAX");
  assert.equal(result.length, 1);
  assert.equal(result[0].id, "minimax");
});

test("model search text includes existing backend metadata", () => {
  const text = modelSearchText(models[4]);
  assert.match(text, /chatgpt/);
  assert.match(text, /openai/);
});

test("model library is sorted alphabetically without mutating source models", () => {
  const sourceOrder = models.map((model) => model.name);
  const sorted = sortModelsByDisplayName(models).map((model) => model.name);

  assert.deepEqual(sorted, [
    "ChatGPT",
    "Claude",
    "DeepSeek",
    "Doubao",
    "Gemini",
    "GLM-5",
    "Kimi",
    "MiniMax",
    "Qwen",
  ]);
  assert.deepEqual(models.map((model) => model.name), sourceOrder);
});

test("model search results remain alphabetically sorted", () => {
  assert.deepEqual(
    filterModels(models, "g").map((model) => model.name),
    ["ChatGPT", "Gemini", "GLM-5"],
  );
});

test("custom models are searchable by display name, api model id, description, and custom badge", () => {
  const custom = {
    id: "custom:12",
    name: "My Llama",
    provider: "custom",
    model: "llama-3.1-70b",
    description: "Company private endpoint",
    is_custom: true,
  };
  const extended = [...models, custom];

  assert.deepEqual(filterModels(extended, "llama").map((model) => model.id), ["custom:12"]);
  assert.deepEqual(filterModels(extended, "private").map((model) => model.id), ["custom:12"]);
  assert.deepEqual(filterModels(extended, "custom").map((model) => model.id), ["custom:12"]);
});
