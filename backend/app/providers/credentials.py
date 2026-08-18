import os
from dataclasses import dataclass

from app.database.api_keys import get_user_provider_key
from app.providers.registry import provider_entry
from app.security.encryption import decrypt_key


@dataclass
class ProviderCredentialResolution:
    model_id: str
    user_id: int | None
    provider_type: str
    api_key: str
    key_source: str
    base_url: str
    model: str

    @property
    def key_exists(self) -> bool:
        return bool(self.api_key)

    @property
    def key_prefix(self) -> str:
        return self.api_key[:5] if self.api_key else ""

    @property
    def key_suffix(self) -> str:
        return self.api_key[-4:] if self.api_key else ""


def resolve_provider_credentials(
    model_id: str,
    user_id: int | None = None,
) -> ProviderCredentialResolution:
    registry_entry = provider_entry(model_id)
    if registry_entry is None:
        raise ValueError(f"Unknown provider: {model_id}")

    connection = registry_entry["connection"]
    env_key = os.getenv(connection["api_key_env"], "")
    api_key = env_key
    key_source = "server_fallback" if env_key else "missing"

    if user_id is not None:
        user_key = get_user_provider_key(user_id, model_id)
        if user_key is not None:
            api_key = decrypt_key(user_key.encrypted_key)
            key_source = "user_database"

    base_url = os.getenv(
        connection["base_url_env"],
        connection["default_base_url"],
    )
    provider_model = os.getenv(
        connection["model_env"],
        connection["default_model"],
    )

    return ProviderCredentialResolution(
        model_id=model_id,
        user_id=user_id,
        provider_type=registry_entry["provider"],
        api_key=api_key,
        key_source=key_source,
        base_url=base_url,
        model=provider_model,
    )


def log_provider_credentials_diagnostic(
    *,
    label: str,
    resolution: ProviderCredentialResolution,
) -> None:
    print(f"[{label}] user_id={resolution.user_id}")
    print(f"[{label}] key_source={resolution.key_source}")
    print(f"[{label}] key_exists={resolution.key_exists}")
    print(f"[{label}] key_prefix={resolution.key_prefix}")
    print(f"[{label}] key_suffix={resolution.key_suffix}")
    print(f"[{label}] base_url={resolution.base_url}")
    print(f"[{label}] model={resolution.model}")
    print(f"[{label}] provider_type={resolution.provider_type}")
