const MODEL_SEARCH_ALIASES = {
  deepseek: ["deep", "deepseek"],
  kimi: ["kimi", "moonshot"],
  doubao: ["doubao", "volcano", "volcengine", "bytedance", "byte"],
  qwen: ["qwen", "aliyun", "alibaba", "tongyi"],
  openai: ["openai", "chatgpt", "gpt"],
  gemini: ["gemini", "google"],
  claude: ["claude", "anthropic"],
  glm: ["glm", "glm-5", "zhipu", "zhipuai", "chatglm"],
  minimax: ["minimax", "mini"],
  custom: ["custom", "自定义"],
};

export function modelSearchTokens(model) {
  const modelId = String(model?.id || "").toLowerCase();
  const aliases = [
    ...(MODEL_SEARCH_ALIASES[modelId] || []),
    ...(model?.is_custom ? MODEL_SEARCH_ALIASES.custom : []),
  ];
  const provider = String(model?.provider || "").toLowerCase();
  const searchableProvider = provider === "openai-compatible" ? "" : model?.provider;
  return [
    model?.id,
    model?.name,
    searchableProvider,
    model?.model,
    model?.model_id,
    model?.description,
    model?.is_custom ? "custom" : "",
    ...aliases,
  ]
    .filter(Boolean)
    .flatMap((value) => String(value).toLowerCase().split(/[\s/_-]+/))
    .filter(Boolean);
}

export function modelSearchText(model) {
  return modelSearchTokens(model).join(" ");
}

export function sortModelsByDisplayName(models) {
  return [...models].sort((first, second) =>
    String(first?.name || "").localeCompare(
      String(second?.name || ""),
      undefined,
      { sensitivity: "base" },
    ),
  );
}

export function filterModels(models, query) {
  const terms = String(query || "")
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  const filtered = terms.length ? models.filter((model) => {
    const tokens = modelSearchTokens(model);
    return terms.every((term) => (
      tokens.some((token) => token.startsWith(term))
    ));
  }) : models;
  return sortModelsByDisplayName(filtered);
}

export const MODEL_SEARCH_ALIASES_FOR_TESTS = MODEL_SEARCH_ALIASES;
