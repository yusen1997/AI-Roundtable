import json
import asyncio

from app.models.chat import ChatMessage, ParticipantConfig
from app.providers.factory import create_provider
from app.simulation.games.werewolf.agent import (
    WerewolfAgent,
    WerewolfAgentAction,
    WerewolfAgentInput,
)
from app.simulation.games.werewolf.prompts import build_werewolf_prompt
from app.simulation.games.werewolf.prompts import (
    build_private_response_prompt,
    build_public_speech_prompt,
    build_wolf_discussion_prompt,
)
from app.simulation.games.werewolf.output_sanitizer import strip_internal_reasoning_blocks
from app.simulation.games.werewolf.role_persona import get_werewolf_role_persona


WEREWOLF_LLM_TIMEOUT_SECONDS = 75


class LLMWerewolfAgent(WerewolfAgent):
    def __init__(
        self,
        *,
        model_id: str,
        persona_type: str = "analyst",
        user_id: int | None = None,
        request_timeout_seconds: float = WEREWOLF_LLM_TIMEOUT_SECONDS,
    ) -> None:
        self.model_id = model_id
        self.persona_type = persona_type
        self.user_id = user_id
        self.request_timeout_seconds = request_timeout_seconds

    async def decide(
        self,
        input: WerewolfAgentInput,
    ) -> WerewolfAgentAction:
        provider = self._provider_for_role(input.role)
        response = await asyncio.wait_for(
            provider.generate(
                [
                    ChatMessage(
                        role="user",
                        speaker="god",
                        content=build_werewolf_prompt(input),
                    )
                ],
                discussion_style="meeting",
            ),
            timeout=self.request_timeout_seconds,
        )
        return self._parse_action(response.content, input.available_actions)

    async def speak(
        self,
        input: WerewolfAgentInput,
        *,
        speech_type: str = "public",
    ) -> str:
        provider = self._provider_for_role(input.role)
        if speech_type == "wolf":
            prompt = build_wolf_discussion_prompt(input)
        elif speech_type == "private":
            prompt = build_private_response_prompt(input)
        else:
            prompt = build_public_speech_prompt(input)
        response = await asyncio.wait_for(
            provider.generate(
                [
                    ChatMessage(
                        role="user",
                        speaker="god",
                        content=prompt,
                    )
                ],
                discussion_style="meeting",
            ),
            timeout=self.request_timeout_seconds,
        )
        content = strip_internal_reasoning_blocks(response.content)
        if not content:
            raise ValueError("Werewolf agent returned empty speech.")
        return content

    def _provider_for_role(self, role: str):
        provider = create_provider(
            ParticipantConfig(
                model=self.model_id,
                persona_type=self.persona_type,
                custom_instruction=get_werewolf_role_persona(role),
            ),
            user_id=self.user_id,
        )
        provider.omit_output_token_parameter = True
        provider.werewolf_mode = True
        return provider

    @staticmethod
    def _parse_action(
        content: str,
        available_actions: list[str],
    ) -> WerewolfAgentAction:
        content = strip_internal_reasoning_blocks(content)
        try:
            payload = json.loads(content.strip())
        except json.JSONDecodeError as error:
            raise ValueError("Werewolf agent returned invalid JSON action.") from error

        action = WerewolfAgentAction.model_validate(payload)
        if action.action not in available_actions and action.action != "skip":
            raise ValueError(
                f"Werewolf agent returned unavailable action: {action.action}"
            )
        return action
