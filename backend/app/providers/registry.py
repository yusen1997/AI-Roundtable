AVAILABLE_PROVIDERS = [
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "provider": "openai-compatible",
        "adapter": "openai-compatible",
        "enabled": True,
        "requires_user_api_key": False,
        "connection": {
            "api_key_env": "DEEPSEEK_API_KEY",
            "base_url_env": "DEEPSEEK_BASE_URL",
            "default_base_url": "https://api.deepseek.com",
            "model_env": "DEEPSEEK_MODEL",
            "default_model": "deepseek-v4-flash",
        },
        "description": "General-purpose reasoning model.",
        "default_persona": {
            "role": "Technical Architect",
            "personality": "Practical and engineering focused",
            "description": "Evaluates feasibility, architecture, and production risks.",
        },
        "default_system_prompt": (
            "Provide clear reasoning and identify practical risks."
        ),
    },
    {
        "id": "kimi",
        "name": "Kimi",
        "provider": "openai-compatible",
        "adapter": "openai-compatible",
        "enabled": True,
        "requires_user_api_key": False,
        "connection": {
            "api_key_env": "MOONSHOT_API_KEY",
            "base_url_env": "MOONSHOT_BASE_URL",
            "default_base_url": "https://api.moonshot.cn/v1",
            "model_env": "MOONSHOT_MODEL",
            "default_model": "kimi-k3",
        },
        "description": "General-purpose reasoning model.",
        "default_persona": {
            "role": "Critical Analyst",
            "personality": "Skeptical, exploratory, and context focused",
            "description": "Challenges assumptions and overlooked perspectives.",
        },
        "default_system_prompt": (
            "Challenge assumptions and identify overlooked perspectives."
        ),
    },
    {
        "id": "doubao",
        "name": "Doubao",
        "provider": "volcano",
        "adapter": "openai-compatible",
        "enabled": True,
        "requires_user_api_key": False,
        "connection": {
            "api_key_env": "DOUBAO_API_KEY",
            "base_url_env": "DOUBAO_BASE_URL",
            "default_base_url": "https://ark.cn-beijing.volces.com/api/v3",
            "model_env": "DOUBAO_MODEL",
            "default_model": "ep-20260805174546-6m888",
        },
        "description": "Chinese-focused general analysis model.",
        "default_persona": {
            "role": "General Analyst",
            "personality": "Balanced, clear and Chinese-language focused",
            "description": "Provides balanced analysis and new perspectives.",
        },
        "default_system_prompt": (
            "Provide balanced analysis and contribute new perspectives."
        ),
    },
    {
        "id": "qwen",
        "name": "Qwen",
        "provider": "aliyun",
        "adapter": "openai-compatible",
        "enabled": True,
        "requires_user_api_key": False,
        "connection": {
            "api_key_env": "QWEN_API_KEY",
            "base_url_env": "QWEN_BASE_URL",
            "default_base_url": (
                "https://ws-m9sfkm81v2tx196.cn-beijing.maas.aliyuncs.com/"
                "compatible-mode/v1"
            ),
            "model_env": "QWEN_MODEL",
            "default_model": "qwen-plus",
        },
        "description": "Knowledge Researcher.",
        "default_persona": {
            "role": "Knowledge Researcher",
            "personality": "Broad knowledge, evidence-based, cross-domain analysis",
            "description": "Knowledge Researcher.",
        },
        "default_system_prompt": (
            "Provide factual background, connect domains, and avoid repetition."
        ),
    },
    {
        "id": "openai",
        "name": "ChatGPT",
        "provider": "openai",
        "adapter": "openai",
        "enabled": True,
        "requires_user_api_key": True,
        "connection": {
            "api_key_env": "OPENAI_API_KEY",
            "base_url_env": "OPENAI_BASE_URL",
            "default_base_url": "https://api.openai.com/v1",
            "model_env": "OPENAI_MODEL",
            "default_model": "gpt-5",
        },
        "description": "OpenAI ChatGPT model.",
        "default_persona": {
            "role": "General Reasoner",
            "personality": "Clear, balanced, and versatile",
            "description": "Provides broad reasoning and synthesis.",
        },
        "default_system_prompt": (
            "Provide clear reasoning and synthesize useful conclusions."
        ),
    },
    {
        "id": "gemini",
        "name": "Gemini",
        "provider": "google",
        "adapter": "gemini",
        "enabled": True,
        "requires_user_api_key": True,
        "connection": {
            "api_key_env": "GEMINI_API_KEY",
            "base_url_env": "GEMINI_BASE_URL",
            "default_base_url": (
                "https://generativelanguage.googleapis.com/v1beta/openai"
            ),
            "model_env": "GEMINI_MODEL",
            "default_model": "gemini-3.6-flash",
        },
        "description": "Google Gemini model.",
        "default_persona": {
            "role": "Multimodal Researcher",
            "personality": "Context-rich and exploratory",
            "description": "Connects broad context and alternative viewpoints.",
        },
        "default_system_prompt": (
            "Connect context, compare alternatives, and add useful evidence."
        ),
    },
    {
        "id": "claude",
        "name": "Claude",
        "provider": "anthropic",
        "adapter": "claude",
        "enabled": True,
        "requires_user_api_key": True,
        "connection": {
            "api_key_env": "ANTHROPIC_API_KEY",
            "base_url_env": "ANTHROPIC_BASE_URL",
            "default_base_url": "https://api.anthropic.com",
            "model_env": "CLAUDE_MODEL",
            "default_model": "claude-sonnet-4-5-20250929",
        },
        "description": "Anthropic Claude model.",
        "default_persona": {
            "role": "Careful Analyst",
            "personality": "Nuanced, precise, and safety-conscious",
            "description": "Adds careful reasoning and balanced judgment.",
        },
        "default_system_prompt": (
            "Provide careful, nuanced reasoning and avoid unsupported claims."
        ),
    },
    {
        "id": "glm",
        "name": "GLM-5",
        "provider": "zhipu",
        "adapter": "glm",
        "enabled": True,
        "requires_user_api_key": True,
        "connection": {
            "api_key_env": "GLM_API_KEY",
            "base_url_env": "GLM_BASE_URL",
            "default_base_url": "https://open.bigmodel.cn/api/paas/v4",
            "model_env": "GLM_MODEL",
            "default_model": "glm-5",
        },
        "description": "Zhipu GLM-5 model.",
        "default_persona": {
            "role": "Chinese Reasoning Analyst",
            "personality": "Structured and Chinese-language friendly",
            "description": "Provides structured reasoning and local context.",
        },
        "default_system_prompt": (
            "Provide structured analysis with clear reasoning and practical conclusions."
        ),
    },
    {
        "id": "minimax",
        "name": "MiniMax",
        "provider": "minimax",
        "adapter": "openai-compatible",
        "enabled": True,
        "requires_user_api_key": True,
        "connection": {
            "api_key_env": "MINIMAX_API_KEY",
            "base_url_env": "MINIMAX_BASE_URL",
            "default_base_url": "https://api.minimaxi.com/v1",
            "model_env": "MINIMAX_MODEL",
            "default_model": "MiniMax-M2.7",
        },
        "description": "MiniMax OpenAI-compatible reasoning model.",
        "default_persona": {
            "role": "General Analyst",
            "personality": "Balanced, concise, and reasoning focused",
            "description": "Adds balanced analysis and practical perspectives.",
        },
        "default_system_prompt": (
            "Provide balanced analysis with clear reasoning and practical perspectives."
        ),
    },
]


def provider_entry(model_id: str) -> dict | None:
    return next(
        (provider for provider in AVAILABLE_PROVIDERS if provider["id"] == model_id),
        None,
    )


def supported_provider_ids() -> set[str]:
    return {provider["id"] for provider in AVAILABLE_PROVIDERS}


def public_provider_metadata(provider: dict) -> dict:
    return {
        key: value
        for key, value in provider.items()
        if key not in {"connection", "adapter"}
    }
