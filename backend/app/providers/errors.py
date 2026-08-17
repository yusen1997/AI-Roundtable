from dataclasses import dataclass
from typing import Any


@dataclass
class ProviderErrorInfo:
    error_type: str
    message: str
    detail: str


def summarize_provider_error(
    *,
    provider_name: str,
    model: str | None,
    error: Exception,
) -> ProviderErrorInfo:
    """Return a user-safe provider error summary plus technical detail."""

    raw_detail = str(error)
    normalized = raw_detail.lower()
    identity = f"{provider_name} {model or ''}".lower()

    if (
        "unsupported parameter" in normalized
        and "max_tokens" in normalized
    ):
        return ProviderErrorInfo(
            error_type="model_configuration",
            message=(
                f"{provider_name}\n"
                "⚠ Model configuration error\n"
                "模型参数配置错误"
            ),
            detail=raw_detail,
        )

    if (
        "no longer available" in normalized
        or "model unavailable" in normalized
        or ("gemini" in identity and "404" in normalized)
    ):
        return ProviderErrorInfo(
            error_type="model_unavailable",
            message=(
                f"{provider_name}\n"
                "⚠ Model unavailable\n"
                "当前模型已不可用"
            ),
            detail=raw_detail,
        )

    if (
        "claude" in identity
        or "anthropic" in normalized
        or "api.anthropic.com" in normalized
    ):
        return ProviderErrorInfo(
            error_type="provider_configuration",
            message=(
                f"{provider_name}\n"
                "⚠ Provider connection/configuration error\n"
                "模型服务配置异常"
            ),
            detail=raw_detail,
        )

    return ProviderErrorInfo(
        error_type="provider_error",
        message=(
            f"{provider_name}\n"
            "⚠ Provider request failed\n"
            "模型请求失败"
        ),
        detail=raw_detail,
    )


def provider_model(provider: Any) -> str | None:
    return getattr(provider, "model_name", None) or getattr(provider, "model", None)
