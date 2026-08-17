import os

from fastapi import APIRouter

from app.providers.registry import AVAILABLE_PROVIDERS, public_provider_metadata
from app.providers.capabilities import get_model_capabilities


router = APIRouter(
    prefix="/api/models",
    tags=["Models"],
)


@router.get("")
async def get_models():
    return [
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
