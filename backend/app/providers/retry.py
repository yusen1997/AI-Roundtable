import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TypeVar

from app.providers.errors import (
    AuthenticationError,
    InvalidRequestError,
    ModelUnavailableError,
    ProviderError,
    RateLimitError,
    TimeoutError,
    normalize_provider_error,
)


T = TypeVar("T")


@dataclass
class ProviderRetryPolicy:
    retry_delay: float = 0.0
    retry_counts: dict[type[ProviderError], int] = field(default_factory=lambda: {
        TimeoutError: 2,
        RateLimitError: 1,
        ModelUnavailableError: 1,
        AuthenticationError: 0,
        InvalidRequestError: 0,
    })

    async def run(
        self,
        operation: Callable[[], Awaitable[T]],
        *,
        provider_name: str | None = None,
        model: str | None = None,
    ) -> T:
        attempt = 0
        while True:
            try:
                return await operation()
            except Exception as error:
                provider_error = normalize_provider_error(
                    error,
                    provider_name=provider_name,
                    model=model,
                )
                if attempt >= self._max_retry(provider_error):
                    raise provider_error from error
                attempt += 1
                if self.retry_delay > 0:
                    await asyncio.sleep(self.retry_delay)

    def _max_retry(self, error: ProviderError) -> int:
        for error_type, count in self.retry_counts.items():
            if isinstance(error, error_type):
                return count
        return 0
