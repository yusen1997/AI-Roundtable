AVAILABLE_PROVIDERS = [
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "provider": "openai-compatible",
        "adapter": "openai-compatible",
        "enabled": True,
        "connection": {
            "api_key_env": "DEEPSEEK_API_KEY",
            "base_url_env": "DEEPSEEK_BASE_URL",
            "default_base_url": "https://api.deepseek.com",
            "model_env": "DEEPSEEK_MODEL",
            "default_model": "deepseek-v4-flash",
        },
        "description": "General-purpose reasoning model.\n通用推理模型。",
        "default_persona": {
            "role": "Technical Architect",
            "personality": "Practical and engineering focused",
            "description": "Evaluates feasibility, architecture, and production risks.",
        },
        "default_system_prompt": (
            "You are participating in a multi-agent discussion.\n"
            "你正在参与多AI讨论。\n"
            "Analyze other participants' opinions carefully.\n"
            "请认真分析其他参与者观点。\n"
            "Provide clear reasoning and add new insights.\n"
            "提供清晰推理，并提出新的洞见。"
        ),
    },
    {
        "id": "kimi",
        "name": "Kimi",
        "provider": "openai-compatible",
        "adapter": "openai-compatible",
        "enabled": True,
        "connection": {
            "api_key_env": "MOONSHOT_API_KEY",
            "base_url_env": "MOONSHOT_BASE_URL",
            "default_base_url": "https://api.moonshot.cn/v1",
            "model_env": "MOONSHOT_MODEL",
            "default_model": "kimi-k3",
        },
        "description": "General-purpose reasoning model.\n通用推理模型。",
        "default_persona": {
            "role": "Critical Analyst",
            "personality": "Skeptical, exploratory, and context focused",
            "description": "Challenges assumptions and identifies overlooked perspectives.",
        },
        "default_system_prompt": (
            "You are participating in a multi-agent discussion.\n"
            "你正在参与多AI讨论。\n"
            "Analyze other participants' opinions carefully.\n"
            "请认真分析其他参与者观点。\n"
            "Provide clear reasoning and add new insights.\n"
            "提供清晰推理，并提出新的洞见。"
        ),
    },
    {
        "id": "doubao",
        "name": "Doubao",
        "provider": "volcano",
        "adapter": "openai-compatible",
        "enabled": True,
        "connection": {
            "api_key_env": "DOUBAO_API_KEY",
            "base_url_env": "DOUBAO_BASE_URL",
            "default_base_url": "https://ark.cn-beijing.volces.com/api/v3",
            "model_env": "DOUBAO_MODEL",
            "default_model": "ep-20260805174546-6m888",
        },
        "description": "Chinese-focused general analysis model.\n中文优化的通用分析模型。",
        "default_persona": {
            "role": "General Analyst",
            "personality": "Balanced, clear and Chinese-language focused",
            "description": "Provides balanced analysis and new perspectives.",
        },
        "default_system_prompt": (
            "Provide balanced analysis and contribute new perspectives.\n"
            "提供均衡的分析，并贡献新的视角。"
        ),
    },
    {
        "id": "qwen",
        "name": "Qwen",
        "provider": "aliyun",
        "adapter": "openai-compatible",
        "enabled": True,
        "connection": {
            "api_key_env": "QWEN_API_KEY",
            "base_url_env": "QWEN_BASE_URL",
            "default_base_url": "https://ws-m9sfkm81v2tx196.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
            "model_env": "QWEN_MODEL",
            "default_model": "qwen-plus",
        },
        "description": "Knowledge Researcher\n知识研究员",
        "default_persona": {
            "role": "Knowledge Researcher",
            "personality": "Broad knowledge, evidence-based, cross-domain analysis",
            "description": "Knowledge Researcher\n知识研究员",
        },
        "default_system_prompt": (
            "Provide factual background, connect different domains, add knowledge "
            "and alternative perspectives. Avoid repeating existing arguments.\n"
            "提供事实背景，连接不同领域，补充知识和替代视角，避免重复已有论点。"
        ),
    },
]


def provider_entry(model_id: str) -> dict | None:
    return next(
        (provider for provider in AVAILABLE_PROVIDERS if provider["id"] == model_id),
        None,
    )


def public_provider_metadata(provider: dict) -> dict:
    return {
        key: value
        for key, value in provider.items()
        if key not in {"connection", "adapter"}
    }
