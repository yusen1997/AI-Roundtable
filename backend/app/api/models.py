import os

from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordBearer

from app.auth.jwt import decode_access_token
from app.database.custom_models import list_custom_models
from app.database.users import get_user_by_id
from app.models.custom_model import custom_model_capabilities
from app.models.user import User
from app.providers.registry import AVAILABLE_PROVIDERS, public_provider_metadata
from app.providers.capabilities import get_model_capabilities


router = APIRouter(
    prefix="/api/models",
    tags=["Models"],
)
optional_oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def get_optional_current_user(token: str | None = Depends(optional_oauth2)) -> User | None:
    if not token:
        return None
    try:
        user_id = decode_access_token(token)
    except ValueError:
        return None
    return get_user_by_id(user_id)


@router.get("")
async def get_models(current_user: User | None = Depends(get_optional_current_user)):
    if not isinstance(current_user, User):
        current_user = None

    system_models = [
        {
            **public_provider_metadata(provider),
            "model": os.getenv(
                provider["connection"]["model_env"],
                provider["connection"]["default_model"],
            ),
            "capabilities": get_model_capabilities(provider["id"]),
        }
        for provider in AVAILABLE_PROVIDERS
    ]
    if current_user is None:
        return system_models

    custom_models = [
        {
            "id": f"custom:{record.id}",
            "name": record.display_name,
            "provider": "custom",
            "provider_type": record.provider_type,
            "enabled": record.is_enabled,
            "requires_user_api_key": record.encrypted_api_key is None,
            "model": record.model_id,
            "description": record.description or "User custom OpenAI-compatible model.",
            "is_custom": True,
            "owner_user_id": current_user.id,
            "icon_type": record.icon_type,
            "icon_value": record.icon_value,
            "capabilities": custom_model_capabilities(record),
            "last_test_status": record.last_test_status,
        }
        for record in list_custom_models(current_user.id)
        if record.is_enabled
    ]
    return [*system_models, *custom_models]
