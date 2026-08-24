from pathlib import Path

from dotenv import load_dotenv

from app.database.custom_models import get_custom_model
from app.models.chat import ParticipantConfig
from app.models.custom_model import custom_model_capabilities
from app.memory.memory_service import inject_memories_into_system_prompt
from app.personas.templates import build_persona_prompt
from app.providers.claude_provider import ClaudeProvider
from app.providers.credentials import (
    log_provider_credentials_diagnostic,
    resolve_provider_credentials,
)
from app.providers.gemini_provider import GeminiProvider
from app.providers.glm_provider import GLMProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.openai_provider import OpenAIProvider
from app.providers.registry import provider_entry


DOTENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=DOTENV_PATH)


def provider_class_for_adapter(adapter: str):
    provider_classes = {
        "openai-compatible": OpenAICompatibleProvider,
        "openai": OpenAIProvider,
        "gemini": GeminiProvider,
        "claude": ClaudeProvider,
        "glm": GLMProvider,
    }
    return provider_classes.get(adapter)


def create_provider(
    participant: ParticipantConfig,
    user_id: int | None = None,
):
    model_id = participant.model
    if model_id.startswith("custom:"):
        return create_custom_provider(participant, user_id=user_id)

    registry_entry = provider_entry(model_id)
    if registry_entry is None or not registry_entry.get("enabled", False):
        raise ValueError(
            f"Provider {model_id} is not available.\n"
            f"Model provider {model_id} is unavailable."
        )

    adapter = registry_entry.get("adapter", registry_entry["provider"])
    provider_class = provider_class_for_adapter(adapter)
    if provider_class is None:
        raise ValueError(
            f"Unsupported provider adapter: {adapter}.\n"
            f"Provider adapter {adapter} is not supported."
        )

    temperature = participant.temperature if participant.temperature is not None else 0.7
    provider_name = registry_entry["name"]
    persona_prompt = build_persona_prompt(
        model_name=provider_name,
        persona_type=participant.persona_id or participant.persona_type,
        custom_instruction=participant.custom_instruction,
    )
    persona_prompt = inject_memories_into_system_prompt(
        persona_prompt,
        user_id=user_id,
        agent_name=provider_name,
    )

    credentials = resolve_provider_credentials(model_id, user_id=user_id)
    max_tokens = participant.max_tokens

    if model_id == "qwen":
        print(f"Qwen API key exists: {credentials.key_exists}")

    if model_id == "minimax":
        log_provider_credentials_diagnostic(
            label="MINIMAX",
            resolution=credentials,
        )

    provider = provider_class(
        name=provider_name,
        system_prompt=persona_prompt,
        api_key=credentials.api_key,
        base_url=credentials.base_url,
        model=credentials.model,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    provider.persona_type = participant.persona_type
    return provider


def create_custom_provider(
    participant: ParticipantConfig,
    user_id: int | None,
):
    if user_id is None:
        raise ValueError(
            "Custom models require an authenticated user.\n"
            "自定义模型需要登录用户。"
        )
    try:
        custom_model_id = int(participant.model.split(":", 1)[1])
    except (IndexError, ValueError) as error:
        raise ValueError("Invalid custom model identifier.") from error

    record = get_custom_model(user_id, custom_model_id)
    if record is None or not record.is_enabled:
        raise ValueError(
            "Custom model not found or unavailable.\n"
            "未找到自定义模型或该模型不可用。"
        )

    from app.security.encryption import decrypt_key

    api_key = (
        decrypt_key(record.encrypted_api_key)
        if record.encrypted_api_key
        else "not-required"
    )
    temperature = (
        record.temperature_value
        if participant.temperature is None
        else participant.temperature
    )
    persona_prompt = build_persona_prompt(
        model_name=record.display_name,
        persona_type=participant.persona_id or participant.persona_type,
        custom_instruction=participant.custom_instruction,
    )
    persona_prompt = inject_memories_into_system_prompt(
        persona_prompt,
        user_id=user_id,
        agent_name=record.display_name,
    )
    provider = OpenAICompatibleProvider(
        name=record.display_name,
        system_prompt=persona_prompt,
        api_key=api_key,
        base_url=record.base_url,
        model=record.model_id,
        temperature=temperature,
        max_tokens=participant.max_tokens,
        capabilities=custom_model_capabilities(record),
        supports_streaming=record.supports_streaming,
        supports_system_prompt=record.supports_system_prompt,
    )
    provider.persona_type = participant.persona_type
    provider.custom_model_id = record.id
    return provider
