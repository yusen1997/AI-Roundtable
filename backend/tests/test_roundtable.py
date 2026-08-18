import io
import unittest
import json
import os
import tempfile
import uuid
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from app.models.chat import ChatMessage, ParticipantConfig, RoundtableRequest
from app.models.open_conversation import ChatMessage as OpenChatMessage
from app.models.open_conversation import ChatSession
from app.models.session import Session, SessionMessage
from app.models.user import User
from app.models.persona import PersonaConfig
from app.personas.templates import PERSONA_TEMPLATES, build_persona_prompt
from app.database.session_memory import (
    create_session,
    get_messages,
    get_session,
    save_message,
)
from app.database.api_keys import create_or_update_api_key
from app.database.users import create_user
from app.api.sessions import (
    ContinueSessionRequest,
    continue_session,
    get_session_by_id,
)
from app.api.roundtable import (
    RetrySummaryRequest,
    retry_round_summary,
    run_roundtable,
    stream_roundtable,
)
from app.api.chatroom import (
    ChatRoomMessageRequest,
    CreateChatRoomRequest,
    create_chatroom,
    serialize_chatroom_event,
    serialize_message,
    send_chatroom_message,
    stream_chatroom_message,
)
from app.api.models import get_models
from app.orchestrator.roundtable import RoundtableOrchestrator
from app.providers.fake import FakeProvider
from app.providers.factory import create_provider
from app.providers.credentials import resolve_provider_credentials
from app.providers.claude_provider import ClaudeProvider
from app.providers.gemini_provider import GeminiProvider
from app.providers.glm_provider import GLMProvider
from app.providers.openai_compatible import OpenAICompatibleProvider
from app.providers.openai_provider import OpenAIProvider
from app.providers.capabilities import get_model_capabilities
from app.providers.registry import provider_entry
from app.providers.response_styles import (
    KIMI_COMPLETENESS_INSTRUCTION,
    STYLE_CONFIG,
)
from app.utils.mention import parse_mentions
from app.database.database import initialize_database
from app.services.context_builder import build_context, estimate_context_tokens


class FakeCompletions:
    def __init__(self, responses=None) -> None:
        self.responses = responses or [("Complete answer.", "stop")]
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        content, finish_reason = self.responses[index]
        if kwargs.get("stream"):
            midpoint = max(1, len(content) // 2)
            chunks = [content[:midpoint], content[midpoint:]] if content else []

            async def iterator():
                for part in chunks:
                    if part:
                        yield SimpleNamespace(choices=[SimpleNamespace(
                            delta=SimpleNamespace(content=part), finish_reason=None,
                        )])
                yield SimpleNamespace(choices=[SimpleNamespace(
                    delta=SimpleNamespace(content=None), finish_reason=finish_reason,
                )])

            return iterator()
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=content),
                    finish_reason=finish_reason,
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
            ),
        )


class ContextAwareProvider:
    name = "DeepSeek"

    def __init__(self):
        self.received_messages = []

    async def generate(self, messages, discussion_style="meeting"):
        self.received_messages = messages
        previous_ai_messages = [
            message.content
            for message in messages
            if message.role == "assistant"
        ]
        return ChatMessage(
            role="assistant",
            speaker=self.name,
            content=(
                "I reconsidered the previous conclusion using "
                f"{len(previous_ai_messages)} earlier AI responses."
            ),
        )


class RecordingProvider:
    def __init__(self, name, moderator=False):
        self.name = name
        self.moderator = moderator
        self.received_contexts = []

    async def generate(self, messages, discussion_style="meeting"):
        self.received_contexts.append([message.model_copy() for message in messages])
        round_index = len(self.received_contexts)
        content = (
            f"SUMMARY-{round_index}"
            if self.moderator
            else f"RAW-{self.name}-ROUND-{round_index}"
        )
        return ChatMessage(role="assistant", speaker=self.name, content=content)


class FailingProvider:
    def __init__(self, name="Claude", model_name="claude-sonnet-4-5-20250929"):
        self.name = name
        self.model_name = model_name
        self.calls = 0

    async def generate(self, messages, discussion_style="meeting"):
        self.calls += 1
        raise RuntimeError(
            "Client error '404 Not Found' for url "
            "'https://api.anthropic.com/v1/messages'"
        )


class RoundtableTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def parse_sse(chunks):
        raw = "".join(chunks)
        return [
            json.loads(frame.split("data:", 1)[1].strip())
            for frame in raw.split("\n\n")
            if frame.strip().startswith("data:")
        ]
    def test_only_one_moderator_is_allowed(self):
        with self.assertRaises(ValueError):
            RoundtableRequest(
                topic="Invalid moderators",
                participants=[
                    {"model": "deepseek", "persona_type": "moderator"},
                    {"model": "qwen", "persona_type": "moderator"},
                ],
            )

    def test_moderator_is_required_and_always_moved_to_last_seat(self):
        automatic = RoundtableRequest(
            topic="Automatic moderator",
            participants=[{"model": "deepseek"}, {"model": "kimi"}],
        )
        self.assertEqual(automatic.participants[-1].persona_type, "moderator")

        reordered = RoundtableRequest(
            topic="Reordered moderator",
            participants=[
                {"model": "deepseek", "persona_type": "moderator"},
                {"model": "kimi"},
                {"model": "qwen"},
            ],
        )
        self.assertEqual(
            [participant.model for participant in reordered.participants],
            ["kimi", "qwen", "deepseek"],
        )
        self.assertEqual(reordered.participants[-1].persona_type, "moderator")

    def test_any_registered_model_can_become_moderator(self):
        environment = {
            "DEEPSEEK_API_KEY": "test",
            "MOONSHOT_API_KEY": "test",
            "QWEN_API_KEY": "test",
        }
        with patch.dict(os.environ, environment):
            for model in ("deepseek", "kimi", "qwen"):
                provider = create_provider(ParticipantConfig(
                    model=model,
                    persona_type="moderator",
                ))
                self.assertEqual(provider.persona_type, "moderator")
                self.assertIn(
                    PERSONA_TEMPLATES["moderator"],
                    provider.system_prompt,
                )

    async def test_moderator_runs_last_and_rolling_summary_replaces_raw_history(self):
        first = RecordingProvider("DeepSeek")
        second = RecordingProvider("Kimi")
        moderator = RecordingProvider("Qwen", moderator=True)
        session = Session(
            id="rolling-summary-session",
            mode="structured",
            title="Rolling summary topic",
        )
        orchestrator = RoundtableOrchestrator(
            providers=[first, second],
            moderator_provider=moderator,
            session=session,
            turn_timeout_seconds=1,
        )

        turns = await orchestrator.run("Rolling summary topic", rounds=2)

        self.assertEqual(
            [(turn.round_number, turn.speaker) for turn in turns],
            [
                (1, "DeepSeek"), (1, "Kimi"), (1, "Qwen"),
                (2, "DeepSeek"), (2, "Kimi"), (2, "Qwen"),
            ],
        )
        second_round_context = "\n".join(
            message.content for message in first.received_contexts[1]
        )
        self.assertIn("SUMMARY-1", second_round_context)
        self.assertNotIn("RAW-DeepSeek-ROUND-1", second_round_context)
        self.assertNotIn("RAW-Kimi-ROUND-1", second_round_context)
        self.assertEqual(session.summary, "SUMMARY-2")
        self.assertEqual(
            [summary.content for summary in session.round_summaries],
            ["SUMMARY-1", "SUMMARY-2"],
        )
        moderator_second_context = "\n".join(
            message.content for message in moderator.received_contexts[1]
        )
        self.assertNotIn("SUMMARY-1", moderator_second_context)

    async def test_moderator_failure_keeps_completed_participant_turns(self):
        first = RecordingProvider("DeepSeek")
        moderator = FailingProvider()
        session = Session(
            id="moderator-failure-session",
            mode="structured",
            title="Moderator failure topic",
        )
        orchestrator = RoundtableOrchestrator(
            providers=[first],
            moderator_provider=moderator,
            session=session,
            turn_timeout_seconds=1,
            max_retries=0,
        )

        turns = await orchestrator.run("Moderator failure topic", rounds=1)

        self.assertEqual(turns[0].speaker, "DeepSeek")
        self.assertEqual(turns[0].status, "completed")
        self.assertEqual(turns[1].speaker, "Claude")
        self.assertEqual(turns[1].status, "failed")
        self.assertEqual(turns[1].error_type, "provider_configuration")
        self.assertIn("Provider connection/configuration error", turns[1].error)
        self.assertEqual(session.round_summaries, [])

    async def test_failed_moderator_summary_can_be_retried_without_rerunning_ai(self):
        session = create_session(
            Session(
                id="retry-summary-session",
                mode="structured",
                title="Retry summary topic",
                participants=[
                    ParticipantConfig(model="deepseek").model_dump(),
                    ParticipantConfig(model="claude", persona_type="moderator").model_dump(),
                ],
            )
        )
        save_message(SessionMessage(
            session_id=session.id,
            speaker="user",
            role="user",
            content="Retry summary topic",
            round_number=0,
            message_type="discussion",
        ))
        save_message(SessionMessage(
            session_id=session.id,
            speaker="DeepSeek",
            role="assistant",
            content="Completed participant answer.",
            round_number=1,
            message_type="discussion",
        ))
        moderator = RecordingProvider("Claude", moderator=True)

        with patch(
            "app.api.roundtable.create_provider",
            return_value=moderator,
        ):
            response = await retry_round_summary(
                session.id,
                RetrySummaryRequest(round_number=1),
            )

        self.assertEqual(response["turn"]["status"], "completed")
        self.assertEqual(response["turn"]["speaker"], "Claude")
        self.assertEqual(
            moderator.received_contexts[0][-1].content,
            "Completed participant answer.",
        )
        stored = get_session(session.id)
        messages = get_messages(session.id)
        self.assertEqual(stored.round_summaries[0].round_number, 1)
        self.assertEqual(
            [message.speaker for message in messages if message.role == "assistant"],
            ["DeepSeek", "Claude"],
        )

    async def test_three_agents_and_moderator_produce_eight_ordered_turns(self):
        agents = [
            RecordingProvider("DeepSeek"),
            RecordingProvider("Kimi"),
            RecordingProvider("Doubao"),
        ]
        moderator = RecordingProvider("Qwen", moderator=True)
        session = Session(
            id="three-agents-summary-session",
            mode="structured",
            title="Memory compression",
        )
        turns = await RoundtableOrchestrator(
            providers=agents,
            moderator_provider=moderator,
            session=session,
            turn_timeout_seconds=1,
        ).run("Memory compression", rounds=2)

        self.assertEqual(
            [(turn.round_number, turn.speaker) for turn in turns],
            [
                (1, "DeepSeek"), (1, "Kimi"), (1, "Doubao"), (1, "Qwen"),
                (2, "DeepSeek"), (2, "Kimi"), (2, "Doubao"), (2, "Qwen"),
            ],
        )
        second_round = "\n".join(
            message.content for message in agents[0].received_contexts[1]
        )
        self.assertIn("SUMMARY-1", second_round)
        self.assertNotIn("RAW-DeepSeek-ROUND-1", second_round)
        self.assertNotIn("RAW-Kimi-ROUND-1", second_round)
        self.assertNotIn("RAW-Doubao-ROUND-1", second_round)

    async def test_moderator_summary_and_complete_history_are_persisted(self):
        request = RoundtableRequest(
            topic="Persist moderator history",
            rounds=2,
            participants=[
                {"model": "deepseek"},
                {"model": "kimi"},
                {"model": "qwen", "persona_type": "moderator"},
            ],
        )
        with patch(
            "app.api.roundtable.create_provider",
            side_effect=lambda participant: RecordingProvider(
                self.fake_provider_for(participant).name,
                moderator=participant.persona_type == "moderator",
            ),
        ):
            response = await run_roundtable(request)

        stored = await get_session_by_id(response.discussion_id)
        messages = stored["messages"]
        self.assertEqual(len(messages), 7)
        self.assertEqual(
            [message.message_type for message in messages[1:]],
            ["discussion", "discussion", "summary"] * 2,
        )
        self.assertEqual(stored["session"].summary, "SUMMARY-2")
        self.assertEqual(
            [summary.round_number for summary in stored["session"].round_summaries],
            [1, 2],
        )

    def test_context_builder_keeps_summary_and_latest_messages_under_limit(self):
        session = Session(
            id="bounded-context",
            mode="structured",
            title="Bounded context",
            summary="LATEST SUMMARY",
        )
        messages = [
            ChatMessage(role="assistant", speaker=f"AI-{index}", content="x" * 4000)
            for index in range(10)
        ]
        context = build_context(session, messages, max_chars=6000)

        self.assertIn("LATEST SUMMARY", "\n".join(item.content for item in context))
        self.assertLessEqual(estimate_context_tokens(context), 1600)
    @classmethod
    def setUpClass(cls):
        cls.database_directory = tempfile.TemporaryDirectory()
        cls.previous_database_path = os.environ.get("AI_ROUNDTABLE_DB_PATH")
        os.environ["AI_ROUNDTABLE_DB_PATH"] = os.path.join(
            cls.database_directory.name,
            "tests.db",
        )

    @classmethod
    def tearDownClass(cls):
        if cls.previous_database_path is None:
            os.environ.pop("AI_ROUNDTABLE_DB_PATH", None)
        else:
            os.environ["AI_ROUNDTABLE_DB_PATH"] = cls.previous_database_path
        cls.database_directory.cleanup()

    def test_persona_config_loads_reusable_identity(self):
        persona = PersonaConfig.model_validate({
            "name": "DeepSeek",
            "model": "deepseek",
            "role": "Technical Architect",
            "personality": "Practical and engineering focused",
            "system_prompt": "Analyze technical feasibility.",
            "description": "Architecture specialist",
        })

        self.assertEqual(persona.role, "Technical Architect")
        self.assertEqual(persona.model, "deepseek")

    def test_participant_without_persona_uses_compatible_defaults(self):
        participant = ParticipantConfig(model="deepseek")
        persona = participant.resolved_persona("DeepSeek")

        self.assertEqual(persona.name, "DeepSeek")
        self.assertEqual(persona.role, "AI Participant")
        self.assertEqual(persona.personality, "General AI assistant")

    def test_predefined_persona_and_custom_instruction_are_passed_to_provider(self):
        participant = ParticipantConfig(
            model="deepseek",
            persona_type="debater",
            custom_instruction="Focus on production risks.",
        )
        provider = create_provider(participant)

        self.assertEqual(provider.name, "DeepSeek")
        self.assertIn(PERSONA_TEMPLATES["debater"], provider.system_prompt)
        self.assertIn("Focus on production risks.", provider.system_prompt)
        self.assertIn("Plan your conclusion first.", provider.system_prompt)

    def test_persona_prompts_are_concise_and_legacy_participant_maps_to_analyst(self):
        legacy = ParticipantConfig.model_validate({
            "model": "deepseek",
            "persona_type": "participant",
        })
        self.assertEqual(legacy.persona_type, "analyst")

        for persona_type in PERSONA_TEMPLATES:
            prompt = build_persona_prompt("DeepSeek", persona_type)
            # Conservative word-based guard; these prompts are well below 120 tokens.
            self.assertLessEqual(len(prompt.split()), 90)
            self.assertIn("Finish your main viewpoint before details.", prompt)

    def test_extended_persona_registry_is_model_independent_and_saved(self):
        for model in ("deepseek", "kimi", "qwen", "doubao"):
            participant = ParticipantConfig(
                model=model,
                persona_id="researcher",
            )
            self.assertEqual(participant.persona_id, "researcher")
            self.assertEqual(participant.persona_type, "researcher")
            self.assertEqual(
                participant.persona_prompt,
                PERSONA_TEMPLATES["researcher"],
            )
        self.assertIn("strategist", PERSONA_TEMPLATES)
        participant = ParticipantConfig(model="deepseek", persona_id="strategist")
        create_session(Session(
            id="persona-template-session",
            mode="structured",
            title="Persona persistence",
            participants=[participant.model_dump()],
        ))
        saved = get_session("persona-template-session")
        self.assertEqual(saved.participants[0]["persona_id"], "strategist")
        self.assertEqual(
            saved.participants[0]["persona_prompt"],
            PERSONA_TEMPLATES["strategist"],
        )

    def test_mention_parser_extracts_kimi_and_cleans_text(self):
        result = parse_mentions("@Kimi hello")

        self.assertEqual(result["mentions"], ["kimi"])
        self.assertEqual(result["clean_text"], "hello")

    def test_sqlite_session_persists_across_new_connections(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "persistence.db")
            with patch.dict(os.environ, {"AI_ROUNDTABLE_DB_PATH": path}):
                session = create_session(Session(
                    id="persistent-session",
                    mode="open_chat",
                    title="Persistent conversation",
                    participants=[{"model": "deepseek"}],
                ))
                save_message(SessionMessage(
                    session_id=session.id,
                    speaker="user",
                    role="user",
                    content="Keep this after restart",
                    message_type="chat",
                ))
                initialize_database()

                restored = get_session(session.id)
                restored_messages = get_messages(session.id)

            self.assertEqual(restored.title, "Persistent conversation")
            self.assertEqual(restored_messages[0].content, "Keep this after restart")

    def test_mention_parser_ignores_unknown_models(self):
        result = parse_mentions("@Unknown hello")

        self.assertEqual(result["mentions"], [])
        self.assertEqual(result["clean_text"], "@Unknown hello")

    @staticmethod
    def fake_provider_for(participant):
        display_name = {
            "deepseek": "DeepSeek",
            "kimi": "Kimi",
            "doubao": "Doubao",
            "qwen": "Qwen",
            "openai": "ChatGPT",
            "gemini": "Gemini",
            "claude": "Claude",
            "glm": "GLM-5",
            "minimax": "MiniMax",
        }[participant.model]
        return FakeProvider(
            name=display_name,
            role="participant",
            personality="balanced",
            system_prompt=participant.system_prompt or "Discuss clearly.",
            delay_seconds=0,
        )

    def make_openai_provider(
        self,
        system_prompt: str,
        responses=None,
        *,
        name="DeepSeek",
        model="deepseek",
        temperature=0.7,
    ):
        provider = object.__new__(OpenAICompatibleProvider)
        provider.name = name
        provider.system_prompt = system_prompt
        provider.model = model
        provider.temperature = temperature
        completions = FakeCompletions(responses)
        provider.client = SimpleNamespace(
            chat=SimpleNamespace(completions=completions)
        )
        return provider, completions

    async def test_normal_requests_use_default_budget_and_persona(self):
        custom_prompt = (
            "Always identify the main technical risk.\n"
            "始终识别最重要的技术风险。"
        )
        provider, completions = self.make_openai_provider(custom_prompt)

        output = io.StringIO()
        with redirect_stdout(output):
            reply = await provider.generate(
                [ChatMessage(role="user", content="Test topic")],
                discussion_style="debate",
            )

        self.assertEqual(completions.calls[0]["max_tokens"], 1500)
        self.assertIn(custom_prompt, completions.calls[0]["messages"][0]["content"])
        self.assertIn("Discussion mode: DEBATE", completions.calls[0]["messages"][0]["content"])
        self.assertIn(
            STYLE_CONFIG["normal"]["instruction"],
            completions.calls[0]["messages"][1]["content"],
        )
        self.assertEqual(reply.speaker, "DeepSeek")
        self.assertTrue(reply.content.strip())
        self.assertIn("Finish Reason: stop", output.getvalue())

    def test_system_prompt_requires_latest_user_language_and_final_only_output(self):
        for name, model in (("DeepSeek", "deepseek-chat"), ("Kimi", "kimi-k3")):
            provider, _ = self.make_openai_provider(
                "Discuss clearly.", name=name, model=model,
            )
            api_messages = provider._build_messages([
                ChatMessage(role="user", content="AI会不会取代程序员？"),
            ])
            system_prompt = api_messages[0]["content"]

            self.assertIn("answer entirely in Chinese", system_prompt)
            self.assertIn("never expose internal analysis", system_prompt)
            self.assertIn("Keep your response focused", system_prompt)

    async def test_response_styles_control_provider_tokens_and_instructions(self):
        expected = (
            ("DeepSeek", "deepseek-chat", "short", 800),
            ("DeepSeek", "deepseek-chat", "normal", 1500),
            ("DeepSeek", "deepseek-chat", "detailed", 3000),
            ("Kimi", "kimi-k3", "short", 1000),
            ("Kimi", "kimi-k3", "normal", 2000),
            ("Kimi", "kimi-k3", "detailed", 5000),
            ("Qwen", "qwen-plus", "detailed", 3000),
            ("Doubao", "doubao-seed", "normal", 1500),
            ("MiniMax", "MiniMax-M2.7", "detailed", 3000),
        )
        for name, model, style, max_tokens in expected:
            provider, completions = self.make_openai_provider(
                "Discuss clearly.", name=name, model=model,
            )
            provider.response_style = style
            await provider.generate([
                ChatMessage(role="user", content="Test response budget"),
            ])

            call = completions.calls[0]
            token_parameter = (
                "max_completion_tokens"
                if name in {"ChatGPT", "MiniMax"}
                else "max_tokens"
            )
            self.assertEqual(call[token_parameter], max_tokens)
            self.assertEqual(call["messages"][1]["role"], "system")
            self.assertIn(STYLE_CONFIG[style]["instruction"], call["messages"][1]["content"])
            if name == "Kimi":
                self.assertIn(KIMI_COMPLETENESS_INSTRUCTION, call["messages"][1]["content"])

        kimi, _ = self.make_openai_provider(
            "Discuss clearly.", name="Kimi", model="kimi-k3",
        )
        kimi.max_tokens = 6000
        self.assertEqual(kimi._configured_max_tokens(), 5000)

    async def test_unlimited_response_style_omits_openai_compatible_token_budget(self):
        for name, model in (
            ("DeepSeek", "deepseek-chat"),
            ("ChatGPT", "gpt-5"),
            ("Kimi", "kimi-k3"),
            ("MiniMax", "MiniMax-M2.7"),
        ):
            provider, completions = self.make_openai_provider(
                "Discuss clearly.",
                name=name,
                model=model,
            )
            provider.response_style = "unlimited"

            await provider.generate([
                ChatMessage(role="user", content="Reply naturally."),
            ])

            call = completions.calls[0]
            self.assertNotIn("max_tokens", call)
            self.assertNotIn("max_completion_tokens", call)
            self.assertIn(
                STYLE_CONFIG["unlimited"]["instruction"],
                call["messages"][1]["content"],
            )

    async def test_unlimited_stream_omits_openai_compatible_token_budget(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("OK", "stop")],
            name="ChatGPT",
            model="gpt-5",
        )
        provider.response_style = "unlimited"

        events = [
            event
            async for event in provider.stream_chat([
                ChatMessage(role="user", content="Reply exactly: OK")
            ])
        ]

        self.assertEqual(events[-1]["type"], "done")
        self.assertNotIn("max_tokens", completions.calls[0])
        self.assertNotIn("max_completion_tokens", completions.calls[0])
        self.assertEqual(completions.calls[0]["temperature"], 1.0)

    def test_claude_unlimited_uses_provider_safe_required_max_tokens(self):
        provider = object.__new__(ClaudeProvider)
        provider.name = "Claude"
        provider.system_prompt = "Discuss clearly."
        provider.model = "claude-sonnet"
        provider.temperature = 0.7
        provider.max_tokens = None
        provider.response_style = "unlimited"

        self.assertIsNone(provider._configured_max_tokens())
        self.assertEqual(provider._provider_required_max_tokens(None), 8000)
        self.assertIn(
            STYLE_CONFIG["unlimited"]["instruction"],
            provider._system_prompt("meeting"),
        )

    async def test_openai_compatible_stream_chat_yields_tokens_and_done(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("首先给出结论。", "length")],
            name="Kimi",
            model="kimi-k3",
        )
        events = []
        async for event in provider.stream_chat([
            ChatMessage(role="user", content="测试实时输出"),
        ]):
            events.append(event)

        self.assertGreaterEqual(
            len([event for event in events if event["type"] == "token"]), 2
        )
        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue(events[-1]["truncated"])
        self.assertTrue(completions.calls[0]["stream"])

    async def test_openai_new_models_use_max_completion_tokens(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="ChatGPT",
            model="gpt-5",
        )

        await provider.generate([ChatMessage(role="user", content="Reply exactly: OK")])

        self.assertIn("max_completion_tokens", completions.calls[0])
        self.assertNotIn("max_tokens", completions.calls[0])
        self.assertEqual(completions.calls[0]["max_completion_tokens"], 1500)
        self.assertEqual(completions.calls[0]["temperature"], 1.0)

    async def test_chatgpt_temperature_values_are_fixed_to_one(self):
        for requested_temperature in (0.1, 0.7, 1.5):
            provider, completions = self.make_openai_provider(
                "Discuss clearly.",
                name="ChatGPT",
                model="gpt-5",
                temperature=requested_temperature,
            )

            await provider.generate([
                ChatMessage(role="user", content="Reply exactly: OK")
            ])

            self.assertEqual(completions.calls[0]["temperature"], 1.0)

    async def test_openai_new_models_stream_use_max_completion_tokens(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("OK", "stop")],
            name="ChatGPT",
            model="gpt-5",
        )

        events = [
            event
            async for event in provider.stream_chat([
                ChatMessage(role="user", content="Reply exactly: OK")
            ])
        ]

        self.assertEqual(events[-1]["type"], "done")
        self.assertIn("max_completion_tokens", completions.calls[0])
        self.assertNotIn("max_tokens", completions.calls[0])
        self.assertEqual(completions.calls[0]["temperature"], 1.0)
        self.assertTrue(completions.calls[0]["stream"])

    async def test_stream_chat_uses_temperature_capabilities(self):
        expected = (
            ("ChatGPT", "gpt-5", 1.0),
            ("Kimi", "kimi-k3", 1.0),
            ("DeepSeek", "deepseek-chat", 0.7),
            ("Qwen", "qwen-plus", 0.7),
            ("MiniMax", "MiniMax-M2.7", 0.7),
        )
        for name, model, temperature in expected:
            provider, completions = self.make_openai_provider(
                "Discuss clearly.",
                responses=[("OK", "stop")],
                name=name,
                model=model,
                temperature=0.7,
            )

            events = [
                event
                async for event in provider.stream_chat([
                    ChatMessage(role="user", content="Reply exactly: OK")
                ])
            ]

            self.assertEqual(events[-1]["type"], "done")
            self.assertEqual(completions.calls[0]["temperature"], temperature)
            unsupported_parameters = {
                "top_p",
                "frequency_penalty",
                "presence_penalty",
                "stop",
            }
            self.assertFalse(unsupported_parameters & completions.calls[0].keys())

    async def test_internal_planning_output_is_rewritten_once(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[
                ("My role is analyst. Let me think. Draft: answer", "stop"),
                ("程序员的工作会改变，但不会被整体取代。", "stop"),
            ],
            name="Kimi",
            model="kimi-k3",
        )

        reply = await provider.generate([
            ChatMessage(role="user", content="AI会不会取代程序员？"),
        ])

        self.assertEqual(len(completions.calls), 2)
        self.assertEqual(reply.content, "程序员的工作会改变，但不会被整体取代。")
        rewrite_messages = completions.calls[1]["messages"]
        self.assertIn("contained internal planning", rewrite_messages[-1]["content"])
        self.assertEqual(rewrite_messages[-2]["role"], "assistant")

    async def test_kimi_temperature_point_seven_is_fixed_to_one(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="Kimi",
            model="kimi-k2",
            temperature=0.7,
        )
        output = io.StringIO()

        with redirect_stdout(output):
            await provider.generate(
                [ChatMessage(role="user", content="Test topic")]
            )

        self.assertEqual(completions.calls[0]["temperature"], 1.0)
        self.assertIn("Model: kimi-k2", output.getvalue())
        self.assertIn("Requested temperature: 0.7", output.getvalue())
        self.assertIn("Effective temperature: 1.0", output.getvalue())

    async def test_kimi_temperature_one_point_five_is_fixed_to_one(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="Kimi",
            model="moonshot-v1-32k",
            temperature=1.5,
        )

        await provider.generate(
            [ChatMessage(role="user", content="Test topic")]
        )

        self.assertEqual(completions.calls[0]["temperature"], 1.0)

    async def test_deepseek_keeps_requested_temperature(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="DeepSeek",
            model="deepseek-chat",
            temperature=0.7,
        )

        await provider.generate(
            [ChatMessage(role="user", content="Test topic")]
        )

        self.assertEqual(completions.calls[0]["temperature"], 0.7)

    async def test_kimi_point_three_is_adapted_to_one(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="Kimi",
            model="kimi-k2",
            temperature=0.3,
        )
        await provider.generate([ChatMessage(role="user", content="Test topic")])
        self.assertEqual(completions.calls[0]["temperature"], 1.0)

    async def test_deepseek_point_three_remains_variable(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="DeepSeek",
            model="deepseek-chat",
            temperature=0.3,
        )
        await provider.generate([ChatMessage(role="user", content="Test topic")])
        self.assertEqual(completions.calls[0]["temperature"], 0.3)

    async def test_retry_reuses_adapted_temperature(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("", "stop"), ("Recovered answer.", "stop")],
            name="Kimi",
            model="moonshot-v1-8k",
            temperature=0.3,
        )

        await provider.generate(
            [ChatMessage(role="user", content="Test topic")]
        )

        self.assertEqual(
            [call["temperature"] for call in completions.calls],
            [1.0, 1.0],
        )

    def test_kimi_chat_history_uses_provider_identity_formatting(self):
        provider, _ = self.make_openai_provider(
            "Discuss clearly.",
            name="Kimi",
            model="moonshot-v1-8k",
        )
        history = [
            ChatMessage(role="user", speaker="user", content="Initial question"),
            ChatMessage(role="assistant", speaker="DeepSeek", content="DeepSeek answer"),
            ChatMessage(role="assistant", speaker="Kimi", content="Kimi's earlier answer"),
        ]

        api_messages = provider._build_messages(history, "meeting")

        self.assertEqual(api_messages[2]["role"], "user")
        self.assertEqual(api_messages[3]["role"], "user")
        self.assertEqual(api_messages[3]["content"], "DeepSeek said:\n\nDeepSeek answer")
        self.assertEqual(api_messages[4]["role"], "assistant")
        self.assertEqual(api_messages[4]["content"], "Kimi's earlier answer")

    def test_capability_registry_matches_model_families(self):
        self.assertEqual(
            get_model_capabilities("kimi-k2")["temperature"]["value"],
            1.0,
        )
        self.assertEqual(
            get_model_capabilities("moonshot-v1-32k")["temperature"]["mode"],
            "fixed",
        )
        self.assertEqual(
            get_model_capabilities("deepseek-chat")["temperature"]["mode"],
            "variable",
        )
        self.assertEqual(
            get_model_capabilities("kimi-k3")["max_tokens"],
            {"mode": "variable", "default": 2000, "min": 500, "max": 5000},
        )
        self.assertEqual(
            get_model_capabilities("doubao", "Doubao")["max_tokens"]["default"],
            2000,
        )
        self.assertEqual(
            get_model_capabilities("MiniMax-M2.7", "MiniMax")["token_parameter"],
            "max_completion_tokens",
        )
        self.assertEqual(
            get_model_capabilities("MiniMax-M2.7")["temperature"]["max"],
            2.0,
        )

    async def test_models_endpoint_returns_capability_metadata(self):
        models = await get_models()
        by_id = {model["id"]: model for model in models}

        self.assertEqual(
            by_id["deepseek"]["capabilities"]["temperature"],
            {"mode": "variable", "default": 0.7, "min": 0.0, "max": 1.5},
        )
        self.assertEqual(
            by_id["kimi"]["capabilities"]["temperature"],
            {"mode": "fixed", "value": 1.0},
        )
        self.assertEqual(by_id["deepseek"]["provider"], "openai-compatible")
        self.assertEqual(by_id["kimi"]["capabilities"]["max_tokens"]["default"], 2000)
        self.assertEqual(by_id["doubao"]["capabilities"]["max_tokens"]["default"], 2000)
        self.assertEqual(by_id["minimax"]["capabilities"]["max_tokens"]["max"], 204800)
        self.assertTrue(by_id["deepseek"]["enabled"])
        self.assertNotIn("connection", by_id["deepseek"])

    async def test_doubao_appears_in_models_endpoint(self):
        models = await get_models()
        doubao = next(model for model in models if model["id"] == "doubao")

        self.assertEqual(doubao["name"], "Doubao")
        self.assertEqual(doubao["provider"], "volcano")
        self.assertTrue(doubao["enabled"])
        self.assertEqual(
            doubao["capabilities"]["temperature"]["max"],
            1.0,
        )

    async def test_qwen_appears_in_models_endpoint(self):
        models = await get_models()
        qwen = next(model for model in models if model["id"] == "qwen")

        self.assertEqual(qwen["name"], "Qwen")
        self.assertEqual(qwen["provider"], "aliyun")
        self.assertTrue(qwen["enabled"])
        self.assertEqual(qwen["capabilities"]["temperature"]["max"], 2.0)

    async def test_new_providers_appear_in_models_endpoint(self):
        models = await get_models()
        by_id = {model["id"]: model for model in models}

        self.assertEqual(by_id["openai"]["name"], "ChatGPT")
        self.assertEqual(by_id["openai"]["provider"], "openai")
        self.assertTrue(by_id["openai"]["requires_user_api_key"])
        self.assertEqual(by_id["gemini"]["name"], "Gemini")
        self.assertEqual(by_id["gemini"]["provider"], "google")
        self.assertEqual(by_id["claude"]["name"], "Claude")
        self.assertEqual(by_id["claude"]["provider"], "anthropic")
        self.assertEqual(by_id["glm"]["name"], "GLM-5")
        self.assertEqual(by_id["glm"]["provider"], "zhipu")
        self.assertEqual(by_id["minimax"]["name"], "MiniMax")
        self.assertEqual(by_id["minimax"]["provider"], "minimax")
        self.assertTrue(by_id["minimax"]["requires_user_api_key"])
        self.assertNotIn("connection", by_id["openai"])
        self.assertEqual(
            by_id["openai"]["capabilities"]["temperature"],
            {"mode": "fixed", "value": 1.0},
        )

    async def test_gemini_metadata_does_not_use_deprecated_model(self):
        models = await get_models()
        gemini = next(model for model in models if model["id"] == "gemini")
        registry = provider_entry("gemini")

        self.assertNotEqual(
            registry["connection"]["default_model"],
            "gemini-2.5-pro",
        )
        self.assertEqual(gemini["model"], registry["connection"]["default_model"])
        self.assertNotEqual(gemini["model"], "gemini-2.5-pro")

    def test_claude_uses_anthropic_provider_and_normalizes_endpoint(self):
        with patch.dict(os.environ, {
            "ANTHROPIC_API_KEY": "claude-test-key",
            "ANTHROPIC_BASE_URL": "https://api.anthropic.com/v1",
            "CLAUDE_MODEL": "claude-test",
        }):
            claude = create_provider(ParticipantConfig(model="claude"))

        self.assertIsInstance(claude, ClaudeProvider)
        self.assertNotIsInstance(claude, OpenAICompatibleProvider)
        self.assertEqual(
            claude.messages_endpoint,
            "https://api.anthropic.com/v1/messages",
        )
        self.assertEqual(
            ClaudeProvider._normalize_messages_endpoint(
                "https://api.anthropic.com/v1/messages"
            ),
            "https://api.anthropic.com/v1/messages",
        )
        self.assertEqual(
            ClaudeProvider._normalize_messages_endpoint(
                "https://api.anthropic.com"
            ),
            "https://api.anthropic.com/v1/messages",
        )

    def test_new_provider_classes_initialize_from_environment(self):
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "openai-test-key",
            "OPENAI_MODEL": "gpt-5-test",
            "GEMINI_API_KEY": "gemini-test-key",
            "GEMINI_MODEL": "gemini-test",
            "ANTHROPIC_API_KEY": "claude-test-key",
            "CLAUDE_MODEL": "claude-test",
            "GLM_API_KEY": "glm-test-key",
            "GLM_MODEL": "glm-test",
            "MINIMAX_API_KEY": "minimax-test-key",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            openai = create_provider(ParticipantConfig(model="openai"))
            gemini = create_provider(ParticipantConfig(model="gemini"))
            claude = create_provider(ParticipantConfig(model="claude"))
            glm = create_provider(ParticipantConfig(model="glm"))
            minimax = create_provider(ParticipantConfig(model="minimax"))

        self.assertIsInstance(openai, OpenAIProvider)
        self.assertEqual(openai.name, "ChatGPT")
        self.assertEqual(openai.model_name, "gpt-5-test")
        self.assertIsInstance(gemini, GeminiProvider)
        self.assertEqual(gemini.model_name, "gemini-test")
        self.assertIsInstance(claude, ClaudeProvider)
        self.assertEqual(claude.model_name, "claude-test")
        self.assertIsInstance(glm, GLMProvider)
        self.assertEqual(glm.model_name, "glm-test")
        self.assertIsInstance(minimax, OpenAICompatibleProvider)
        self.assertEqual(minimax.name, "MiniMax")
        self.assertEqual(minimax.model_name, "MiniMax-M2.7-test")

    async def test_missing_new_provider_key_returns_friendly_error_on_call(self):
        with patch.dict(os.environ, {
            "OPENAI_API_KEY": "",
            "OPENAI_MODEL": "gpt-5-test",
        }):
            provider = create_provider(ParticipantConfig(model="openai"))

        with self.assertRaisesRegex(RuntimeError, "API key is not configured"):
            await provider.generate([
                ChatMessage(role="user", content="Test missing key"),
            ])

    async def test_missing_minimax_key_returns_friendly_error_on_call(self):
        with patch.dict(os.environ, {
            "MINIMAX_API_KEY": "",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            provider = create_provider(ParticipantConfig(model="minimax"))

        with self.assertRaisesRegex(RuntimeError, "API key is not configured"):
            await provider.generate([
                ChatMessage(role="user", content="Test missing MiniMax key"),
            ])

    async def test_new_providers_can_participate_with_existing_orchestrators(self):
        request = RoundtableRequest(
            topic="New provider integration",
            rounds=1,
            participants=[
                {"model": "openai"},
                {"model": "gemini"},
                {"model": "claude"},
                {"model": "glm"},
                {"model": "minimax"},
            ],
        )
        with patch(
            "app.api.roundtable.create_provider",
            side_effect=self.fake_provider_for,
        ):
            roundtable = await run_roundtable(request)

        chatroom = await create_chatroom(CreateChatRoomRequest(
            participants=[
                {"model": "openai"},
                {"model": "gemini"},
                {"model": "claude"},
                {"model": "glm"},
                {"model": "minimax"},
            ],
        ))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            chat = await send_chatroom_message(
                chatroom["session_id"],
                ChatRoomMessageRequest(message="Compare new providers"),
            )

        self.assertEqual(
            [turn.speaker for turn in roundtable.turns],
            ["ChatGPT", "Gemini", "Claude", "GLM-5", "MiniMax"],
        )
        self.assertEqual(
            [message.speaker for message in chat.messages],
            ["ChatGPT", "Gemini", "Claude", "GLM-5", "MiniMax"],
        )

    def test_qwen_provider_initializes_from_environment(self):
        output = io.StringIO()
        with patch.dict(os.environ, {
            "QWEN_API_KEY": "test-key",
            "QWEN_BASE_URL": "https://qwen.example/compatible-mode/v1",
            "QWEN_MODEL": "qwen-plus-test",
        }):
            with redirect_stdout(output):
                provider = create_provider(ParticipantConfig(model="qwen"))

        self.assertIsInstance(provider, OpenAICompatibleProvider)
        self.assertEqual(provider.name, "Qwen")
        self.assertEqual(provider.model, "qwen-plus-test")
        self.assertTrue(
            str(provider.client.base_url).startswith(
                "https://qwen.example/compatible-mode/v1"
            )
        )
        self.assertIn(PERSONA_TEMPLATES["analyst"], provider.system_prompt)
        self.assertIn("Qwen API key exists: True", output.getvalue())
        self.assertNotIn("test-key", output.getvalue())

    def test_qwen_credentials_are_passed_to_openai_compatible_provider(self):
        with patch.dict(os.environ, {
            "QWEN_API_KEY": "qwen-secret-test-value",
            "QWEN_BASE_URL": "https://qwen.example/compatible-mode/v1",
            "QWEN_MODEL": "qwen-plus-test",
        }), patch(
            "app.providers.factory.OpenAICompatibleProvider"
        ) as provider_class:
            create_provider(ParticipantConfig(model="qwen"))

        kwargs = provider_class.call_args.kwargs
        self.assertEqual(kwargs["api_key"], "qwen-secret-test-value")
        self.assertEqual(
            kwargs["base_url"],
            "https://qwen.example/compatible-mode/v1",
        )
        self.assertEqual(kwargs["model"], "qwen-plus-test")

    async def test_qwen_temperature_and_openai_compatible_call(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="Qwen",
            model="qwen-plus",
            temperature=0.7,
        )
        reply = await provider.generate([
            ChatMessage(role="user", content="请补充事实背景。"),
        ])

        self.assertEqual(reply.speaker, "Qwen")
        self.assertEqual(completions.calls[0]["model"], "qwen-plus")
        self.assertEqual(completions.calls[0]["temperature"], 0.7)

    async def test_qwen_participates_in_roundtable_and_open_conversation(self):
        request = RoundtableRequest(
            topic="Qwen integration discussion",
            rounds=1,
            participants=[{"model": "qwen"}],
        )
        with patch(
            "app.api.roundtable.create_provider",
            side_effect=self.fake_provider_for,
        ):
            roundtable = await run_roundtable(request)

        chatroom = await create_chatroom(CreateChatRoomRequest(
            participants=[{"model": "qwen"}],
        ))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            chat = await send_chatroom_message(
                chatroom["session_id"],
                ChatRoomMessageRequest(message="Add another perspective"),
            )

        self.assertEqual(roundtable.turns[0].speaker, "Qwen")
        self.assertEqual(chat.messages[0].speaker, "Qwen")

    def test_doubao_provider_initializes_from_environment(self):
        with patch.dict(os.environ, {
            "DOUBAO_API_KEY": "test-key",
            "DOUBAO_BASE_URL": "https://ark.example/api/v3",
            "DOUBAO_MODEL": "ep-test-doubao",
        }):
            provider = create_provider(ParticipantConfig(model="doubao"))

        self.assertIsInstance(provider, OpenAICompatibleProvider)
        self.assertEqual(provider.name, "Doubao")
        self.assertEqual(provider.model, "ep-test-doubao")
        self.assertIn(PERSONA_TEMPLATES["analyst"], provider.system_prompt)

    async def test_doubao_temperature_remains_variable(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="Doubao",
            model="ep-20260805174546-6m888",
            temperature=0.7,
        )
        await provider.generate([ChatMessage(role="user", content="测试豆包")])

        self.assertEqual(completions.calls[0]["temperature"], 0.7)

    async def test_openai_compatible_provider_calls_doubao_endpoint_model(self):
        with patch.dict(os.environ, {
            "DOUBAO_API_KEY": "test-key",
            "DOUBAO_BASE_URL": "https://ark.cn-beijing.volces.com/api/v3",
            "DOUBAO_MODEL": "ep-20260805174546-6m888",
        }):
            provider = create_provider(ParticipantConfig(model="doubao"))
        completions = FakeCompletions([("豆包回复。", "stop")])
        provider.client = SimpleNamespace(
            chat=SimpleNamespace(completions=completions)
        )

        reply = await provider.generate([
            ChatMessage(role="user", content="请分析这个问题。"),
        ])

        self.assertEqual(reply.speaker, "Doubao")
        self.assertEqual(reply.content, "豆包回复。")
        self.assertEqual(
            completions.calls[0]["model"],
            "ep-20260805174546-6m888",
        )

    def test_minimax_provider_initializes_from_environment(self):
        with patch.dict(os.environ, {
            "MINIMAX_API_KEY": "minimax-secret-test-value",
            "MINIMAX_BASE_URL": "https://api.minimax.io/v1",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }), patch(
            "app.providers.factory.OpenAICompatibleProvider"
        ) as provider_class:
            create_provider(ParticipantConfig(model="minimax"))

        kwargs = provider_class.call_args.kwargs
        self.assertEqual(kwargs["name"], "MiniMax")
        self.assertEqual(kwargs["api_key"], "minimax-secret-test-value")
        self.assertEqual(kwargs["base_url"], "https://api.minimax.io/v1")
        self.assertEqual(kwargs["model"], "MiniMax-M2.7-test")

    async def test_minimax_normal_chat_uses_supported_parameters(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            name="MiniMax",
            model="MiniMax-M2.7",
            temperature=0.7,
        )

        reply = await provider.generate([
            ChatMessage(role="user", content="Reply exactly: OK"),
        ])

        call = completions.calls[0]
        self.assertEqual(reply.speaker, "MiniMax")
        self.assertEqual(call["model"], "MiniMax-M2.7")
        self.assertEqual(call["temperature"], 0.7)
        self.assertEqual(call["max_completion_tokens"], 1500)
        self.assertNotIn("max_tokens", call)

    async def test_minimax_stream_chat_uses_supported_parameters(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("OK", "stop")],
            name="MiniMax",
            model="MiniMax-M2.7",
            temperature=1.5,
        )

        events = [
            event
            async for event in provider.stream_chat([
                ChatMessage(role="user", content="Reply exactly: OK"),
            ])
        ]

        call = completions.calls[0]
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(call["temperature"], 1.5)
        self.assertEqual(call["max_completion_tokens"], 1500)
        self.assertTrue(call["stream"])
        self.assertNotIn("max_tokens", call)

    def test_minimax_provider_factory_prefers_user_key_over_env_fallback(self):
        user = create_user(
            username=f"minimax-user-key-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        with patch.dict(os.environ, {
            "API_KEY_ENCRYPTION_SECRET": "test-secret-for-minimax-user-key",
            "MINIMAX_API_KEY": "minimax-server-env-key",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            create_or_update_api_key(user.id, "minimax", "minimax-user-personal-key")
            with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
                create_provider(ParticipantConfig(model="minimax"), user_id=user.id)

        self.assertEqual(
            provider_class.call_args.kwargs["api_key"],
            "minimax-user-personal-key",
        )

    def test_minimax_provider_factory_uses_env_fallback_when_user_key_missing(self):
        user = create_user(
            username=f"minimax-fallback-key-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        with patch.dict(os.environ, {
            "API_KEY_ENCRYPTION_SECRET": "test-secret-for-minimax-fallback",
            "MINIMAX_API_KEY": "minimax-server-fallback-key",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
                create_provider(ParticipantConfig(model="minimax"), user_id=user.id)

        self.assertEqual(
            provider_class.call_args.kwargs["api_key"],
            "minimax-server-fallback-key",
        )

    def test_minimax_key_is_not_logged_during_provider_creation(self):
        output = io.StringIO()
        with patch.dict(os.environ, {
            "MINIMAX_API_KEY": "minimax-secret-value-that-must-not-leak",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            with redirect_stdout(output):
                create_provider(ParticipantConfig(model="minimax"))

        self.assertNotIn("minimax-secret-value-that-must-not-leak", output.getvalue())

    async def test_two_models_complete_two_rounds_in_order(self):
        providers = [
            FakeProvider(
                name="DeepSeek",
                role="participant",
                personality="balanced",
                system_prompt="Discuss clearly.",
                delay_seconds=0,
            ),
            FakeProvider(
                name="Kimi",
                role="participant",
                personality="balanced",
                system_prompt="Discuss clearly.",
                delay_seconds=0,
            ),
        ]
        orchestrator = RoundtableOrchestrator(
            providers=providers,
            discussion_style="meeting",
            turn_timeout_seconds=1,
        )

        turns = await orchestrator.run(topic="Test topic", rounds=2)

        self.assertEqual(
            [(turn.round_number, turn.speaker) for turn in turns],
            [(1, "DeepSeek"), (1, "Kimi"), (2, "DeepSeek"), (2, "Kimi")],
        )
        self.assertTrue(all(turn.status == "completed" for turn in turns))
        self.assertTrue(all(turn.message and turn.message.content.strip() for turn in turns))

    async def test_empty_content_is_retried_automatically(self):
        provider, completions = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("", "stop"), ("Recovered answer.", "stop")],
        )

        reply = await provider.generate(
            [ChatMessage(role="user", content="Test topic")]
        )

        self.assertEqual(len(completions.calls), 2)
        self.assertEqual(reply.content, "Recovered answer.")

    async def test_length_finish_reason_returns_completed_truncated_response(self):
        provider, _ = self.make_openai_provider(
            "Discuss clearly.",
            responses=[("Partial but useful answer.", "length")],
        )

        reply = await provider.generate(
            [ChatMessage(role="user", content="Test topic")]
        )

        self.assertIn("Partial but useful answer.", reply.content)
        self.assertTrue(reply.truncated)
        self.assertEqual(reply.finish_reason, "length")

    def test_response_style_defaults_to_normal_and_accepts_legacy_length(self):
        default_request = RoundtableRequest.model_validate({
            "topic": "Test topic",
            "participants": [{"model": "deepseek"}],
        })
        request = RoundtableRequest.model_validate(
            {
                "topic": "Test topic",
                "response_length": "short",
                "participants": [{"model": "deepseek"}],
            }
        )

        self.assertEqual(default_request.response_style, "normal")
        self.assertIsNone(default_request.response_length)
        self.assertEqual(request.response_style, "short")
        modern = RoundtableRequest.model_validate({
            "topic": "Test topic",
            "response_style": "detailed",
            "participants": [{"model": "deepseek"}],
        })
        self.assertEqual(modern.response_style, "detailed")
        unlimited = RoundtableRequest.model_validate({
            "topic": "Test topic",
            "response_style": "unlimited",
            "participants": [{"model": "deepseek"}],
        })
        self.assertEqual(unlimited.response_style, "unlimited")

    def test_model_name_is_always_provider_identity(self):
        participant = ParticipantConfig.model_validate(
            {
                "model": "deepseek",
                "name": "Custom name from an old client",
                "temperature": 0.7,
            }
        )
        provider = create_provider(participant)

        self.assertEqual(provider.name, "DeepSeek")

    def test_open_conversation_models_are_separate(self):
        session = ChatSession(
            id="session-1",
            title="Long-running group chat",
            participants=[{"model": "deepseek"}, {"model": "kimi"}],
        )
        message = OpenChatMessage(
            id="message-1",
            session_id=session.id,
            speaker="DeepSeek",
            content="Hello from the future chat model.",
        )

        self.assertEqual(message.session_id, session.id)
        self.assertEqual(len(session.participants), 2)

    async def test_common_session_can_store_and_retrieve_messages(self):
        session = create_session(
            Session(
                id="common-session-1",
                mode="structured",
                title="Architecture review",
                participants=[
                    {"model": "deepseek", "temperature": 0.7},
                    {"model": "kimi", "temperature": 0.7},
                ],
            )
        )
        message = save_message(
            SessionMessage(
                session_id=session.id,
                speaker="DeepSeek",
                role="assistant",
                content="The architecture is viable.",
            )
        )

        self.assertEqual(get_session(session.id), session)
        self.assertEqual(get_messages(session.id), [message])

        payload = await get_session_by_id(session.id)
        self.assertEqual(payload["session"].id, session.id)
        self.assertEqual(payload["messages"][0].content, message.content)

    async def test_run_endpoint_persists_topic_and_all_ai_turns(self):
        request = RoundtableRequest(
            topic="Should this architecture use event sourcing?",
            rounds=2,
            participants=[
                {"model": "deepseek", "temperature": 0.7},
                {"model": "kimi", "temperature": 0.7},
            ],
        )

        with patch(
            "app.api.roundtable.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await run_roundtable(request)

        payload = await get_session_by_id(response.discussion_id)
        messages = payload["messages"]

        self.assertEqual(payload["session"].mode, "structured")
        self.assertEqual(messages[0].role, "user")
        self.assertEqual(messages[0].content, request.topic)
        self.assertEqual(messages[0].round_number, 0)
        self.assertEqual(messages[0].message_type, "discussion")
        self.assertEqual(
            [(message.round_number, message.speaker) for message in messages[1:]],
            [(1, "DeepSeek"), (1, "Kimi"), (2, "DeepSeek"), (2, "Kimi")],
        )
        self.assertTrue(all(message.content.strip() for message in messages))
        self.assertEqual(
            [message.message_type for message in messages],
            ["discussion", "discussion", "summary", "discussion", "summary"],
        )

    async def test_stream_endpoint_persists_completed_turns(self):
        request = RoundtableRequest(
            topic="Stream persistence test",
            rounds=1,
            participants=[
                {"model": "deepseek"},
                {"model": "kimi"},
            ],
        )

        with patch(
            "app.api.roundtable.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await stream_roundtable(request)
            raw_chunks = []
            async for chunk in response.body_iterator:
                raw_chunks.append(
                    chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk
                )

        events = self.parse_sse(raw_chunks)
        summary_events = [event for event in events if event["type"] == "summary"]
        self.assertEqual(len(summary_events), 1)
        self.assertEqual(summary_events[0]["round"], 1)
        self.assertEqual(summary_events[0]["speaker"], "Kimi")
        session_id = events[-1]["discussion_id"]
        payload = await get_session_by_id(session_id)

        self.assertEqual(
            [(message.round_number, message.speaker) for message in payload["messages"]],
            [(0, "user"), (1, "DeepSeek"), (1, "Kimi")],
        )

    async def test_continue_session_uses_history_and_persists_both_messages(self):
        request = RoundtableRequest(
            topic="Original architecture decision",
            rounds=1,
            participants=[
                {"model": "deepseek"},
                {"model": "kimi"},
            ],
        )
        with patch(
            "app.api.roundtable.create_provider",
            side_effect=self.fake_provider_for,
        ):
            roundtable_response = await run_roundtable(request)

        session_id = roundtable_response.discussion_id
        messages_before = get_messages(session_id)
        provider = ContextAwareProvider()
        continuation_text = "Please reconsider your previous conclusion."

        with patch(
            "app.api.sessions.create_provider",
            return_value=provider,
        ):
            response = await continue_session(
                session_id,
                ContinueSessionRequest(message=continuation_text),
            )

        messages_after = (await get_session_by_id(session_id))["messages"]

        self.assertEqual(response["session_id"], session_id)
        self.assertEqual(len(messages_after), len(messages_before) + 2)
        self.assertEqual(messages_after[-2].speaker, "user")
        self.assertEqual(messages_after[-2].content, continuation_text)
        self.assertIsNone(messages_after[-2].round_number)
        self.assertEqual(messages_after[-1].speaker, "DeepSeek")
        self.assertIn("previous conclusion", messages_after[-1].content)
        self.assertIsNone(messages_after[-1].round_number)
        self.assertEqual(provider.received_messages[-1].content, continuation_text)
        self.assertTrue(
            any(
                message.role == "assistant"
                for message in provider.received_messages[:-1]
            )
        )

    async def test_open_chat_session_collects_all_ai_responses(self):
        create_response = await create_chatroom(
            CreateChatRoomRequest(
                participants=[
                    {"model": "deepseek", "temperature": 0.7},
                    {"model": "kimi", "temperature": 0.7},
                ]
            )
        )
        session_id = create_response["session_id"]

        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await send_chatroom_message(
                session_id,
                ChatRoomMessageRequest(message="Hello AI group"),
            )

        history = await get_session_by_id(session_id)

        self.assertEqual(history["session"].mode, "open_chat")
        self.assertEqual(response.session_id, session_id)
        self.assertEqual(
            [message.speaker for message in response.messages],
            ["DeepSeek", "Kimi"],
        )
        self.assertEqual(
            [message.speaker for message in history["messages"]],
            ["user", "DeepSeek", "Kimi"],
        )
        self.assertEqual(history["messages"][0].content, "Hello AI group")
        self.assertTrue(
            all(message.content.strip() for message in history["messages"])
        )

    async def test_open_chat_kimi_mention_only_calls_kimi(self):
        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"}, {"model": "kimi"},
        ]))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await send_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@Kimi challenge this opinion"),
            )

        self.assertEqual([message.speaker for message in response.messages], ["Kimi"])
        history = (await get_session_by_id(created["session_id"]))["messages"]
        self.assertEqual(history[0].mentions, ["kimi"])
        self.assertEqual(history[0].content, "challenge this opinion")
        self.assertEqual(history[0].message_type, "chat")
        self.assertEqual(history[1].message_type, "chat")

    async def test_open_chat_all_mention_calls_every_participant(self):
        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"}, {"model": "kimi"},
        ]))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await send_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@all summarize"),
            )

        self.assertEqual(
            [message.speaker for message in response.messages],
            ["DeepSeek", "Kimi"],
        )

    def test_chatroom_sse_serializes_supported_message_shapes(self):
        session_message = SessionMessage(
            session_id="session-1",
            speaker="DeepSeek",
            role="assistant",
            content="Hello",
            message_type="chat",
        )

        pydantic_payload = serialize_message(
            session_message,
            event={"type": "done", "speaker": "DeepSeek"},
            session_id="session-1",
        )
        dict_payload = serialize_message(
            {"speaker": "Kimi", "content": "Hi"},
            event={"type": "done", "speaker": "Kimi"},
            session_id="session-1",
        )
        error_payload = serialize_message(
            "Provider failed",
            event={"type": "error", "speaker": "Kimi"},
            session_id="session-1",
        )
        done_string_payload = serialize_message(
            "Plain text answer",
            event={"type": "done", "speaker": "Qwen"},
            session_id="session-1",
        )
        none_payload = serialize_message(
            None,
            event={"type": "status", "speaker": "Qwen"},
            session_id="session-1",
        )

        self.assertEqual(pydantic_payload["content"], "Hello")
        self.assertEqual(dict_payload["content"], "Hi")
        self.assertEqual(error_payload, "Provider failed")
        self.assertEqual(done_string_payload["content"], "Plain text answer")
        self.assertEqual(done_string_payload["message_type"], "chat")
        self.assertIsNone(none_payload)

    def test_chatroom_sse_event_serialization_keeps_contract(self):
        payload = serialize_chatroom_event(
            {
                "type": "done",
                "speaker": "Gemini",
                "message": "Hello from Gemini",
                "truncated": False,
            },
            session_id="session-2",
        )

        self.assertEqual(payload["type"], "done")
        self.assertEqual(payload["message"]["speaker"], "Gemini")
        self.assertEqual(payload["message"]["role"], "assistant")
        self.assertEqual(payload["message"]["content"], "Hello from Gemini")

    def test_chatroom_mentions_resolve_display_names_to_provider_ids(self):
        qwen = parse_mentions("@Qwen 你好")
        deepseek = parse_mentions("@DeepSeek 你好")
        kimi = parse_mentions("@Kimi 你好")
        all_models = parse_mentions("@All 大家好")

        self.assertEqual(qwen["mentions"], ["qwen"])
        self.assertEqual(qwen["clean_text"], "你好")
        self.assertEqual(deepseek["mentions"], ["deepseek"])
        self.assertEqual(kimi["mentions"], ["kimi"])
        self.assertEqual(all_models["mentions"], ["all"])

    async def test_open_chat_qwen_mention_calls_provider_once_and_persists_reply(self):
        class CountingProvider:
            name = "Qwen"

            def __init__(self):
                self.calls = 0

            async def stream_chat(self, messages, discussion_style="meeting"):
                self.calls += 1
                yield {"type": "token", "content": "Hello from Qwen"}
                yield {"type": "done", "finish_reason": "stop", "truncated": False}

        provider = CountingProvider()
        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "qwen"},
        ]))

        with patch(
            "app.orchestrator.chatroom.create_provider",
            return_value=provider,
        ) as factory:
            response = await stream_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@Qwen hello"),
            )
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)

        events = self.parse_sse(chunks)
        history = get_messages(created["session_id"])

        factory.assert_called_once()
        self.assertEqual(provider.calls, 1)
        self.assertEqual(
            [(event["type"], event["speaker"]) for event in events],
            [("status", "Qwen"), ("token", "Qwen"), ("done", "Qwen")],
        )
        self.assertEqual(events[-1]["message"]["content"], "Hello from Qwen")
        self.assertEqual([message.speaker for message in history], ["user", "Qwen"])
        self.assertEqual(history[-1].content, "Hello from Qwen")

    async def test_chatroom_message_endpoint_passes_current_user_id_to_provider_factory(self):
        user = User(
            id=701,
            username="chatroom-user",
            email=None,
            password_hash="hash",
            created_at="2026-01-01T00:00:00+00:00",
        )
        captured_user_ids = []

        class CountingProvider:
            name = "DeepSeek"

            async def stream_chat(self, messages, discussion_style="meeting"):
                yield {"type": "token", "content": "Hello from user key path"}
                yield {"type": "done", "finish_reason": "stop", "truncated": False}

        def provider_for(participant, user_id=None):
            captured_user_ids.append(user_id)
            return CountingProvider()

        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"},
        ]))

        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=provider_for,
        ):
            response = await send_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@DeepSeek hello"),
                current_user=user,
            )

        self.assertEqual(captured_user_ids, [701])
        self.assertEqual(response.messages[0].speaker, "DeepSeek")

    async def test_chatroom_stream_endpoint_passes_current_user_id_to_provider_factory(self):
        user = User(
            id=702,
            username="chatroom-stream-user",
            email=None,
            password_hash="hash",
            created_at="2026-01-01T00:00:00+00:00",
        )
        captured_user_ids = []

        class CountingProvider:
            name = "DeepSeek"

            async def stream_chat(self, messages, discussion_style="meeting"):
                yield {"type": "token", "content": "Hello from stream user key path"}
                yield {"type": "done", "finish_reason": "stop", "truncated": False}

        def provider_for(participant, user_id=None):
            captured_user_ids.append(user_id)
            return CountingProvider()

        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"},
        ]))

        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=provider_for,
        ):
            response = await stream_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@DeepSeek hello"),
                current_user=user,
            )
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)

        events = self.parse_sse(chunks)
        self.assertEqual(captured_user_ids, [702])
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["speaker"], "DeepSeek")

    def test_chatroom_provider_factory_prefers_user_key_over_env_fallback(self):
        user = create_user(
            username=f"user-key-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        with patch.dict(os.environ, {
            "API_KEY_ENCRYPTION_SECRET": "test-secret-for-chatroom-user-key",
            "DEEPSEEK_API_KEY": "server-env-key",
            "DEEPSEEK_MODEL": "deepseek-test",
        }):
            create_or_update_api_key(user.id, "deepseek", "user-personal-key")
            with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
                create_provider(ParticipantConfig(model="deepseek"), user_id=user.id)

        self.assertEqual(provider_class.call_args.kwargs["api_key"], "user-personal-key")

    def test_chatroom_provider_factory_uses_env_fallback_when_user_key_missing(self):
        user = create_user(
            username=f"fallback-key-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        with patch.dict(os.environ, {
            "API_KEY_ENCRYPTION_SECRET": "test-secret-for-chatroom-fallback",
            "DEEPSEEK_API_KEY": "server-fallback-key",
            "DEEPSEEK_MODEL": "deepseek-test",
        }):
            with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
                create_provider(ParticipantConfig(model="deepseek"), user_id=user.id)

        self.assertEqual(provider_class.call_args.kwargs["api_key"], "server-fallback-key")

    def test_chatroom_provider_factory_isolates_user_keys_by_user_id(self):
        user_a = create_user(
            username=f"user-a-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        user_b = create_user(
            username=f"user-b-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        with patch.dict(os.environ, {
            "API_KEY_ENCRYPTION_SECRET": "test-secret-for-chatroom-isolation",
            "DEEPSEEK_API_KEY": "server-fallback-key",
            "DEEPSEEK_MODEL": "deepseek-test",
        }):
            create_or_update_api_key(user_a.id, "deepseek", "user-a-key")
            create_or_update_api_key(user_b.id, "deepseek", "user-b-key")
            with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
                create_provider(ParticipantConfig(model="deepseek"), user_id=user_a.id)
                create_provider(ParticipantConfig(model="deepseek"), user_id=user_b.id)

        first_call, second_call = provider_class.call_args_list
        self.assertEqual(first_call.kwargs["api_key"], "user-a-key")
        self.assertEqual(second_call.kwargs["api_key"], "user-b-key")

    def test_chatroom_user_key_error_does_not_fallback_after_selection(self):
        user = create_user(
            username=f"bad-user-key-{uuid.uuid4().hex}",
            password_hash="hash",
        )
        with patch.dict(os.environ, {
            "API_KEY_ENCRYPTION_SECRET": "test-secret-for-chatroom-bad-key",
            "DEEPSEEK_API_KEY": "server-fallback-key",
            "DEEPSEEK_MODEL": "deepseek-test",
        }):
            create_or_update_api_key(user.id, "deepseek", "bad-user-key")
            with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
                create_provider(ParticipantConfig(model="deepseek"), user_id=user.id)

        self.assertEqual(provider_class.call_args.kwargs["api_key"], "bad-user-key")
        self.assertNotEqual(provider_class.call_args.kwargs["api_key"], "server-fallback-key")

    async def test_open_chat_stream_emits_thinking_before_each_message(self):
        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"}, {"model": "kimi"},
        ]))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await stream_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="Compare both views"),
            )
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)

        events = self.parse_sse(chunks)
        self.assertEqual(
            [(event["type"], event["speaker"]) for event in events],
            [
                ("status", "DeepSeek"),
                ("token", "DeepSeek"),
                ("done", "DeepSeek"),
                ("status", "Kimi"),
                ("token", "Kimi"),
                ("done", "Kimi"),
            ],
        )

    async def test_open_chat_multi_ai_mentions_stream_in_sequence(self):
        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "qwen"}, {"model": "deepseek"}, {"model": "kimi"},
        ]))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            response = await stream_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@Qwen @DeepSeek @Kimi introduce yourselves"),
            )
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)

        events = self.parse_sse(chunks)
        self.assertEqual(
            [(event["type"], event["speaker"]) for event in events],
            [
                ("status", "Qwen"),
                ("token", "Qwen"),
                ("done", "Qwen"),
                ("status", "DeepSeek"),
                ("token", "DeepSeek"),
                ("done", "DeepSeek"),
                ("status", "Kimi"),
                ("token", "Kimi"),
                ("done", "Kimi"),
            ],
        )

    async def test_open_chat_stream_serializes_error_string_and_continues(self):
        class FailingProvider:
            name = "DeepSeek"

            async def stream_chat(self, messages, discussion_style="meeting"):
                raise RuntimeError("provider exploded")
                yield  # pragma: no cover

        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"}, {"model": "kimi"},
        ]))

        def provider_for(participant):
            if participant.model == "deepseek":
                return FailingProvider()
            return self.fake_provider_for(participant)

        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=provider_for,
        ):
            response = await stream_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="@DeepSeek @Kimi introduce yourselves"),
            )
            chunks = []
            async for chunk in response.body_iterator:
                chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk)

        events = self.parse_sse(chunks)
        self.assertEqual(events[0]["type"], "status")
        self.assertEqual(events[1]["type"], "error")
        self.assertEqual(events[1]["speaker"], "DeepSeek")
        self.assertIn("Provider request failed", events[1]["message"])
        self.assertEqual(events[1]["error_type"], "provider_error")
        self.assertEqual(events[1]["error_detail"], "provider exploded")
        self.assertIn(("done", "Kimi"), [
            (event["type"], event["speaker"]) for event in events
        ])
        kimi_done = next(
            event for event in events
            if event["type"] == "done" and event["speaker"] == "Kimi"
        )
        self.assertIsInstance(kimi_done["message"], dict)
        self.assertEqual(kimi_done["message"]["speaker"], "Kimi")

    async def test_open_conversation_history_survives_storage_reconnect(self):
        created = await create_chatroom(CreateChatRoomRequest(participants=[
            {"model": "deepseek"}, {"model": "kimi"},
        ]))
        with patch(
            "app.orchestrator.chatroom.create_provider",
            side_effect=self.fake_provider_for,
        ):
            await send_chatroom_message(
                created["session_id"],
                ChatRoomMessageRequest(message="Persist this group chat"),
            )

        initialize_database()
        restored = await get_session_by_id(created["session_id"])

        self.assertEqual(restored["session"].mode, "open_chat")
        self.assertEqual(
            [message.speaker for message in restored["messages"]],
            ["user", "DeepSeek", "Kimi"],
        )


if __name__ == "__main__":
    unittest.main()
