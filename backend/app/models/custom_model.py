from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.security.url_validation import validate_custom_model_url


ProviderType = Literal["openai_compatible"]
IconType = Literal["initial", "emoji"]
TemperatureMode = Literal["configurable", "fixed", "omit"]
TokenParameter = Literal["max_tokens", "max_completion_tokens", "omit"]


def mask_key(api_key: str | None) -> str | None:
    if not api_key:
        return None
    suffix = api_key[-4:] if len(api_key) >= 4 else api_key
    prefix = api_key[:4] if len(api_key) > 10 else ""
    return f"{prefix}****{suffix}" if prefix else f"****{suffix}"


class CustomModelBase(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    display_name: str = Field(min_length=1, max_length=80)
    provider_type: ProviderType = "openai_compatible"
    base_url: str = Field(min_length=1, max_length=1000)
    model_id: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    icon_type: IconType = "initial"
    icon_value: str = Field(default="", max_length=32)
    supports_streaming: bool = True
    temperature_mode: TemperatureMode = "configurable"
    temperature_value: float = Field(default=0.7, ge=0.0, le=2.0)
    token_parameter: TokenParameter = "max_tokens"
    supports_system_prompt: bool = True
    is_enabled: bool = True

    @field_validator("display_name", "model_id", "icon_value", "description", mode="before")
    @classmethod
    def strip_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        return validate_custom_model_url(value)

    @model_validator(mode="after")
    def normalize_temperature(self):
        if self.temperature_mode == "omit":
            self.temperature_value = 0.7
        return self


class CustomModelCreate(CustomModelBase):
    api_key: str | None = Field(default=None, max_length=4096)
    no_api_key_required: bool = False

    @model_validator(mode="after")
    def require_key_unless_explicitly_disabled(self):
        if not self.no_api_key_required and not (self.api_key or "").strip():
            raise ValueError("API key is required unless No API Key Required is enabled.")
        if self.api_key is not None:
            self.api_key = self.api_key.strip()
        return self


class CustomModelUpdate(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    base_url: str | None = Field(default=None, min_length=1, max_length=1000)
    model_id: str | None = Field(default=None, min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=4096)
    no_api_key_required: bool | None = None
    description: str | None = Field(default=None, max_length=1000)
    icon_type: IconType | None = None
    icon_value: str | None = Field(default=None, max_length=32)
    supports_streaming: bool | None = None
    temperature_mode: TemperatureMode | None = None
    temperature_value: float | None = Field(default=None, ge=0.0, le=2.0)
    token_parameter: TokenParameter | None = None
    supports_system_prompt: bool | None = None
    is_enabled: bool | None = None

    @field_validator("display_name", "model_id", "icon_value", "description", "api_key", mode="before")
    @classmethod
    def strip_optional_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("base_url")
    @classmethod
    def validate_optional_base_url(cls, value: str | None) -> str | None:
        return validate_custom_model_url(value) if value is not None else None


class CustomModelRecord(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: int
    user_id: int
    display_name: str
    provider_type: ProviderType = "openai_compatible"
    base_url: str
    model_id: str
    encrypted_api_key: str | None = None
    icon_type: IconType = "initial"
    icon_value: str = ""
    description: str = ""
    supports_streaming: bool = True
    temperature_mode: TemperatureMode = "configurable"
    temperature_value: float = 0.7
    token_parameter: TokenParameter = "max_tokens"
    supports_system_prompt: bool = True
    is_enabled: bool = True
    created_at: datetime
    updated_at: datetime
    last_test_status: str | None = None
    last_test_message: str | None = None
    last_tested_at: datetime | None = None

    @field_validator(
        "supports_streaming",
        "supports_system_prompt",
        "is_enabled",
        mode="before",
    )
    @classmethod
    def bool_from_sqlite(cls, value):
        return bool(value)


class CustomModelPublic(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: int
    display_name: str
    provider_type: ProviderType
    base_url: str
    model_id: str
    masked_key: str | None = None
    has_api_key: bool
    icon_type: IconType
    icon_value: str
    description: str
    capabilities: dict
    is_enabled: bool
    created_at: datetime
    updated_at: datetime
    last_test_status: str | None = None
    last_test_message: str | None = None
    last_tested_at: datetime | None = None


class CustomModelTestRequest(CustomModelCreate):
    pass


class CustomModelTestResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    success: bool
    latency_ms: int | None = None
    model: str | None = None
    message: str
    error_type: str | None = None
    technical_detail: str | None = None


def custom_model_capabilities(record: CustomModelRecord | CustomModelBase) -> dict:
    temperature: dict
    if record.temperature_mode == "fixed":
        temperature = {"mode": "fixed", "value": record.temperature_value}
    elif record.temperature_mode == "omit":
        temperature = {"mode": "unsupported"}
    else:
        temperature = {
            "mode": "variable",
            "default": record.temperature_value,
            "min": 0.0,
            "max": 2.0,
        }
    return {
        "temperature": temperature,
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
        "token_parameter": record.token_parameter,
        "supports_streaming": record.supports_streaming,
        "supports_system_prompt": record.supports_system_prompt,
    }


def public_from_record(record: CustomModelRecord, decrypted_api_key: str | None = None) -> CustomModelPublic:
    return CustomModelPublic(
        id=record.id,
        display_name=record.display_name,
        provider_type=record.provider_type,
        base_url=record.base_url,
        model_id=record.model_id,
        masked_key=mask_key(decrypted_api_key) if decrypted_api_key else None,
        has_api_key=record.encrypted_api_key is not None,
        icon_type=record.icon_type,
        icon_value=record.icon_value,
        description=record.description,
        capabilities=custom_model_capabilities(record),
        is_enabled=record.is_enabled,
        created_at=record.created_at,
        updated_at=record.updated_at,
        last_test_status=record.last_test_status,
        last_test_message=record.last_test_message,
        last_tested_at=record.last_tested_at,
    )
