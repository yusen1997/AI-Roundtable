from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


SupportedProvider = Literal["deepseek", "kimi", "qwen", "doubao"]


class APIKeyCreate(BaseModel):
    provider: SupportedProvider
    api_key: str = Field(min_length=1, max_length=4096)

    @field_validator("api_key")
    @classmethod
    def reject_blank_key(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("API key cannot be empty. / API Key 不能为空。")
        return normalized


class APIKeyResponse(BaseModel):
    provider: SupportedProvider
    masked_key: str
    created_at: datetime


class APIKeyRecord(BaseModel):
    id: int
    user_id: int
    provider: SupportedProvider
    encrypted_key: str
    created_at: datetime
    updated_at: datetime
