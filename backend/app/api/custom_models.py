import time
import re
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import get_current_user
from app.database.custom_models import (
    create_custom_model,
    delete_custom_model,
    get_custom_model,
    list_custom_models,
    update_custom_model,
    update_custom_model_test_status,
)
from app.models.chat import ChatMessage, ParticipantConfig
from app.models.custom_model import (
    CustomModelCreate,
    CustomModelPublic,
    CustomModelRecord,
    CustomModelTestRequest,
    CustomModelTestResponse,
    CustomModelUpdate,
    public_from_record,
)
from app.models.user import User
from app.providers.errors import summarize_provider_error
from app.providers.factory import create_provider
from app.security.encryption import decrypt_key


router = APIRouter(prefix="/api/custom-models", tags=["Custom Models"])
_TEST_ATTEMPTS: dict[int, deque[float]] = defaultdict(deque)


def _public(record: CustomModelRecord) -> CustomModelPublic:
    decrypted = decrypt_key(record.encrypted_api_key) if record.encrypted_api_key else None
    return public_from_record(record, decrypted_api_key=decrypted)


def _rate_limit(user_id: int) -> None:
    now = time.time()
    attempts = _TEST_ATTEMPTS[user_id]
    while attempts and now - attempts[0] > 60:
        attempts.popleft()
    if len(attempts) >= 10:
        raise HTTPException(
            status_code=429,
            detail="Too many test requests. Please wait and try again.",
        )
    attempts.append(now)


def _redact_secret(text: str | None) -> str | None:
    if not text:
        return text
    return re.sub(r"sk-[A-Za-z0-9._\-]+", "sk-****", text)


@router.get("", response_model=list[CustomModelPublic])
async def get_custom_models(current_user: User = Depends(get_current_user)):
    return [_public(record) for record in list_custom_models(current_user.id)]


@router.post("", response_model=CustomModelPublic, status_code=201)
async def post_custom_model(
    request: CustomModelCreate,
    current_user: User = Depends(get_current_user),
):
    try:
        record = create_custom_model(current_user.id, request)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _public(record)


@router.get("/{model_id}", response_model=CustomModelPublic)
async def get_one_custom_model(
    model_id: int,
    current_user: User = Depends(get_current_user),
):
    record = get_custom_model(current_user.id, model_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Custom model not found.")
    return _public(record)


@router.patch("/{model_id}", response_model=CustomModelPublic)
async def patch_custom_model(
    model_id: int,
    request: CustomModelUpdate,
    current_user: User = Depends(get_current_user),
):
    try:
        record = update_custom_model(current_user.id, model_id, request)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="Custom model not found.")
    return _public(record)


@router.delete("/{model_id}")
async def delete_one_custom_model(
    model_id: int,
    current_user: User = Depends(get_current_user),
):
    deleted = delete_custom_model(current_user.id, model_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Custom model not found.")
    return {"message": "Custom model deleted."}


@router.post("/test", response_model=CustomModelTestResponse)
async def test_unsaved_custom_model(
    request: CustomModelTestRequest,
    current_user: User = Depends(get_current_user),
):
    _rate_limit(current_user.id)
    participant = ParticipantConfig(model="custom:0")
    pseudo = CustomModelRecord(
        id=0,
        user_id=current_user.id,
        display_name=request.display_name,
        provider_type=request.provider_type,
        base_url=request.base_url,
        model_id=request.model_id,
        encrypted_api_key=None,
        icon_type=request.icon_type,
        icon_value=request.icon_value,
        description=request.description,
        supports_streaming=request.supports_streaming,
        temperature_mode=request.temperature_mode,
        temperature_value=request.temperature_value,
        token_parameter=request.token_parameter,
        supports_system_prompt=request.supports_system_prompt,
        is_enabled=request.is_enabled,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    return await _test_record(pseudo, participant, api_key=request.api_key or "not-required")


@router.post("/{model_id}/test", response_model=CustomModelTestResponse)
async def test_saved_custom_model(
    model_id: int,
    current_user: User = Depends(get_current_user),
):
    _rate_limit(current_user.id)
    record = get_custom_model(current_user.id, model_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Custom model not found.")
    result = await _test_saved_record(record, current_user.id)
    update_custom_model_test_status(
        current_user.id,
        model_id,
        status="connected" if result.success else "failed",
        message=result.message,
    )
    return result


async def _test_saved_record(record: CustomModelRecord, user_id: int) -> CustomModelTestResponse:
    participant = ParticipantConfig(model=f"custom:{record.id}", max_tokens=500)
    return await _run_provider_test(lambda: create_provider(participant, user_id=user_id), record.model_id)


async def _test_record(
    record: CustomModelRecord,
    participant: ParticipantConfig,
    *,
    api_key: str,
) -> CustomModelTestResponse:
    from app.providers.openai_compatible import OpenAICompatibleProvider
    from app.models.custom_model import custom_model_capabilities

    def build_provider():
        return OpenAICompatibleProvider(
            name=record.display_name,
            system_prompt="Reply exactly as requested.",
            api_key=api_key,
            base_url=record.base_url,
            model=record.model_id,
            temperature=record.temperature_value,
            max_tokens=500,
            capabilities=custom_model_capabilities(record),
            supports_streaming=record.supports_streaming,
            supports_system_prompt=record.supports_system_prompt,
        )

    return await _run_provider_test(build_provider, record.model_id)


async def _run_provider_test(build_provider, model_id: str) -> CustomModelTestResponse:
    start = time.perf_counter()
    try:
        provider = build_provider()
        response = await provider.generate(
            [ChatMessage(role="user", content="Reply exactly: OK", speaker="user")],
            discussion_style="meeting",
        )
        latency_ms = int((time.perf_counter() - start) * 1000)
        success = response.content.strip().upper() == "OK"
        return CustomModelTestResponse(
            success=success,
            latency_ms=latency_ms,
            model=model_id,
            message="Connected successfully" if success else "Connected, but response was unexpected.",
            error_type=None if success else "UNKNOWN",
            technical_detail=None if success else response.content[:1000],
        )
    except Exception as exc:
        error = summarize_provider_error(
            provider_name="Custom Model",
            model=model_id,
            error=exc,
        )
        return CustomModelTestResponse(
            success=False,
            latency_ms=int((time.perf_counter() - start) * 1000),
            model=model_id,
            message=error.message,
            error_type=error.error_type,
            technical_detail=_redact_secret(error.detail),
        )
