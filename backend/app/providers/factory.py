import os
from pathlib import Path

from dotenv import load_dotenv

from app.models.chat import ParticipantConfig
from app.personas.templates import build_persona_prompt

from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.registry import provider_entry
from app.database.api_keys import get_user_provider_key
from app.security.encryption import decrypt_key


DOTENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=DOTENV_PATH)


def create_provider(
    participant: ParticipantConfig,
    user_id: int | None = None,
):
    model_id = participant.model

    registry_entry = provider_entry(model_id)
    if registry_entry is None or not registry_entry.get("enabled", False):
        raise ValueError(
            f"Provider {model_id} is not available.\n"
            f"模型提供方 {model_id} 不可用。"
        )


    temperature = (
        participant.temperature
        if participant.temperature is not None
        else 0.7
    )

    provider_name = registry_entry["name"]
    persona_prompt = build_persona_prompt(
        model_name=provider_name,
        persona_type=participant.persona_id or participant.persona_type,
        custom_instruction=participant.custom_instruction,
    )


    adapter = registry_entry.get("adapter", registry_entry["provider"])
    if adapter != "openai-compatible":
        raise ValueError(
            f"Unsupported provider adapter: {adapter}.\n"
            f"不支持的模型适配器：{adapter}。"
        )

    connection = registry_entry["connection"]
    api_key = os.getenv(connection["api_key_env"], "")
    if user_id is not None:
        user_key = get_user_provider_key(user_id, model_id)
        if user_key is not None:
            api_key = decrypt_key(user_key.encrypted_key)
    base_url = os.getenv(
        connection["base_url_env"],
        connection["default_base_url"],
    )
    provider_model = os.getenv(
        connection["model_env"],
        connection["default_model"],
    )
    max_tokens = participant.max_tokens
    if model_id == "qwen":
        print(f"Qwen API key exists: {bool(api_key)}")

    provider = OpenAICompatibleProvider(
        name=provider_name,
        system_prompt=persona_prompt,
        api_key=api_key,
        base_url=base_url,
        model=provider_model,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    provider.persona_type = participant.persona_type
    return provider
