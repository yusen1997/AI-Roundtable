from dataclasses import dataclass
from typing import Any


@dataclass
class ProviderErrorInfo:
    error_type: str
    message: str
    detail: str


class ProviderError(RuntimeError):
    """Base provider exception with user-safe message and technical detail."""

    retryable: bool = False
    fallback_allowed: bool = False

    def __init__(
        self,
        message: str,
        *,
        provider_name: str | None = None,
        model: str | None = None,
        detail: str | None = None,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(message)
        self.provider_name = provider_name
        self.model = model
        self.detail = detail or message
        self.original_error = original_error


class AuthenticationError(ProviderError):
    retryable = False
    fallback_allowed = False


class RateLimitError(ProviderError):
    retryable = True
    fallback_allowed = True


class TimeoutError(ProviderError):
    retryable = True
    fallback_allowed = True


class InvalidRequestError(ProviderError):
    retryable = False
    fallback_allowed = False


class ModelUnavailableError(ProviderError):
    retryable = True
    fallback_allowed = True


class ServiceUnavailableError(ProviderError):
    retryable = True
    fallback_allowed = True


def normalize_provider_error(
    error: Exception,
    *,
    provider_name: str | None = None,
    model: str | None = None,
) -> ProviderError:
    if isinstance(error, ProviderError):
        return error

    raw_detail = str(error)
    normalized = raw_detail.lower()
    status_code = getattr(error, "status_code", None) or getattr(
        getattr(error, "response", None),
        "status_code",
        None,
    )

    common_kwargs = {
        "provider_name": provider_name,
        "model": model,
        "detail": raw_detail,
        "original_error": error,
    }
    if status_code in {401, 403} or any(
        phrase in normalized
        for phrase in (
            "api key is not configured",
            "invalid api key",
            "missing credentials",
            "unauthorized",
            "forbidden",
        )
    ):
        return AuthenticationError("Provider authentication failed.", **common_kwargs)
    if status_code == 429 or "rate limit" in normalized or "too many requests" in normalized:
        return RateLimitError("Provider rate limit reached.", **common_kwargs)
    if status_code in {404} or any(
        phrase in normalized
        for phrase in ("model not found", "model unavailable", "no longer available")
    ):
        return ModelUnavailableError("Provider model is unavailable.", **common_kwargs)
    if status_code in {400, 422} or any(
        phrase in normalized
        for phrase in ("unsupported parameter", "invalid request", "invalid parameter")
    ):
        return InvalidRequestError("Provider request is invalid.", **common_kwargs)
    if status_code in {500, 502, 503, 504} or any(
        phrase in normalized
        for phrase in ("service unavailable", "bad gateway", "gateway timeout")
    ):
        return ServiceUnavailableError("Provider service is unavailable.", **common_kwargs)
    if "timeout" in normalized or error.__class__.__name__.lower().endswith("timeouterror"):
        return TimeoutError("Provider request timed out.", **common_kwargs)
    return ProviderError("Provider request failed.", **common_kwargs)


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
