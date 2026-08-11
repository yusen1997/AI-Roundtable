from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import get_current_user
from app.database.api_keys import (
    create_or_update_api_key,
    delete_api_key,
    get_user_api_keys,
)
from app.models.api_key import APIKeyCreate, APIKeyResponse, SupportedProvider
from app.models.user import User
from app.security.encryption import decrypt_key


router = APIRouter(prefix="/api/api-keys", tags=["API Keys"])


def mask_key(api_key: str) -> str:
    if len(api_key) <= 8:
        return "****"
    return f"{api_key[:7]}****{api_key[-4:]}"


@router.get("", response_model=list[APIKeyResponse])
async def list_api_keys(current_user: User = Depends(get_current_user)):
    return [
        APIKeyResponse(
            provider=record.provider,
            masked_key=mask_key(decrypt_key(record.encrypted_key)),
            created_at=record.created_at,
        )
        for record in get_user_api_keys(current_user.id)
    ]


@router.post("", status_code=status.HTTP_200_OK)
async def save_api_key(
    request: APIKeyCreate,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    create_or_update_api_key(current_user.id, request.provider, request.api_key.strip())
    return {"message": "API key saved"}


@router.delete("/{provider}")
async def remove_api_key(
    provider: SupportedProvider,
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    if not delete_api_key(current_user.id, provider):
        raise HTTPException(status_code=404, detail="API key not found.")
    return {"message": "API key deleted"}
