from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.providers.registry import supported_provider_ids


SupportedProvider = str


def validate_supported_provider(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in supported_provider_ids():
        raise ValueError(
            "Unsupported provider. / Unsupported AI provider."
        )
    return normalized


class APIKeyCreate(BaseModel):
    provider: SupportedProvider
    api_key: str = Field(min_length=1, max_length=4096)

    @field_validator("provider")
    @classmethod
    def reject_unknown_provider(cls, value: str) -> str:
        return validate_supported_provider(value)

    @field_validator("api_key")
    @classmethod
    def reject_blank_key(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("API key cannot be empty. / API Key cannot be empty.")
        return normalized


class APIKeyResponse(BaseModel):
    provider: SupportedProvider
    masked_key: str
    created_at: datetime

    @field_validator("provider")
    @classmethod
    def normalize_provider(cls, value: str) -> str:
        return value.strip().lower()


class APIKeyRecord(BaseModel):
    id: int
    user_id: int
    provider: SupportedProvider
    encrypted_key: str
    created_at: datetime
    updated_at: datetime

    @field_validator("provider")
    @classmethod
    def normalize_record_provider(cls, value: str) -> str:
        return value.strip().lower()
