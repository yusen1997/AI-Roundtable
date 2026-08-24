import unittest

from app.models.chat import ChatMessage
from app.providers.base import AIProvider
from app.providers.errors import (
    AuthenticationError,
    InvalidRequestError,
    ModelUnavailableError,
    RateLimitError,
    TimeoutError,
)
from app.providers.fallback import FallbackProviderChain
from app.providers.retry import ProviderRetryPolicy


class ScriptedProvider(AIProvider):
    def __init__(self, name: str, outcomes) -> None:
        self.name = name
        self.role = "tester"
        self.outcomes = list(outcomes)
        self.calls = 0

    async def generate(self, messages, discussion_style="meeting"):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return ChatMessage(role="assistant", speaker=self.name, content=outcome)

    async def stream_chat(
        self,
        messages,
        discussion_style="meeting",
        temperature=None,
        max_tokens=None,
    ):
        reply = await self.generate(messages, discussion_style=discussion_style)
        yield {"type": "token", "content": reply.content}
        yield {"type": "done", "content": reply.content}


class ProviderResilienceTests(unittest.IsolatedAsyncioTestCase):
    async def test_timeout_retries_two_times_then_succeeds(self):
        attempts = 0

        async def operation():
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise TimeoutError("timeout")
            return "ok"

        result = await ProviderRetryPolicy().run(operation, provider_name="MiniMax", model="m")

        self.assertEqual(result, "ok")
        self.assertEqual(attempts, 3)

    async def test_authentication_error_does_not_retry(self):
        attempts = 0

        async def operation():
            nonlocal attempts
            attempts += 1
            raise AuthenticationError("bad key")

        with self.assertRaises(AuthenticationError):
            await ProviderRetryPolicy().run(operation)

        self.assertEqual(attempts, 1)

    async def test_rate_limit_retries_once(self):
        attempts = 0

        async def operation():
            nonlocal attempts
            attempts += 1
            raise RateLimitError("rate limit")

        with self.assertRaises(RateLimitError):
            await ProviderRetryPolicy().run(operation)

        self.assertEqual(attempts, 2)

    async def test_fallback_succeeds_for_model_unavailable(self):
        primary = ScriptedProvider("MiniMax", [ModelUnavailableError("model down")])
        fallback = ScriptedProvider("DeepSeek", ["fallback answer"])
        chain = FallbackProviderChain(primary, [fallback])

        reply = await chain.generate([ChatMessage(role="user", content="hello")])

        self.assertEqual(primary.calls, 1)
        self.assertEqual(fallback.calls, 1)
        self.assertIn("switched to DeepSeek", reply.content)
        self.assertIn("fallback answer", reply.content)

    async def test_authentication_error_does_not_fallback(self):
        primary = ScriptedProvider("MiniMax", [AuthenticationError("bad key")])
        fallback = ScriptedProvider("DeepSeek", ["should not run"])
        chain = FallbackProviderChain(primary, [fallback])

        with self.assertRaises(AuthenticationError):
            await chain.generate([ChatMessage(role="user", content="hello")])

        self.assertEqual(fallback.calls, 0)

    async def test_invalid_request_error_does_not_fallback(self):
        primary = ScriptedProvider("ChatGPT", [InvalidRequestError("bad parameter")])
        fallback = ScriptedProvider("Qwen", ["should not run"])
        chain = FallbackProviderChain(primary, [fallback])

        with self.assertRaises(InvalidRequestError):
            await chain.generate([ChatMessage(role="user", content="hello")])

        self.assertEqual(fallback.calls, 0)

    async def test_all_fallbacks_failed_returns_last_provider_error(self):
        primary = ScriptedProvider("MiniMax", [TimeoutError("timeout")])
        fallback = ScriptedProvider("DeepSeek", [ModelUnavailableError("down")])
        chain = FallbackProviderChain(primary, [fallback])

        with self.assertRaises(ModelUnavailableError):
            await chain.generate([ChatMessage(role="user", content="hello")])


if __name__ == "__main__":
    unittest.main()
