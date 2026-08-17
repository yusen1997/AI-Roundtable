import json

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
from app.simulation.games.werewolf.role_persona import get_werewolf_role_persona


class LLMWerewolfAgent(WerewolfAgent):
    def __init__(
        self,
        *,
        model_id: str,
        persona_type: str = "analyst",
        user_id: int | None = None,
    ) -> None:
        self.model_id = model_id
        self.persona_type = persona_type
        self.user_id = user_id

    async def decide(
        self,
        input: WerewolfAgentInput,
    ) -> WerewolfAgentAction:
        provider = create_provider(
            ParticipantConfig(
                model=self.model_id,
                persona_type=self.persona_type,
                custom_instruction=get_werewolf_role_persona(input.role),
            ),
            user_id=self.user_id,
        )
        response = await provider.generate(
            [
                ChatMessage(
                    role="user",
                    speaker="god",
                    content=build_werewolf_prompt(input),
                )
            ],
            discussion_style="meeting",
        )
        return self._parse_action(response.content, input.available_actions)

    async def speak(
        self,
        input: WerewolfAgentInput,
        *,
        speech_type: str = "public",
    ) -> str:
        provider = create_provider(
            ParticipantConfig(
                model=self.model_id,
                persona_type=self.persona_type,
                custom_instruction=get_werewolf_role_persona(input.role),
            ),
            user_id=self.user_id,
        )
        if speech_type == "wolf":
            prompt = build_wolf_discussion_prompt(input)
        elif speech_type == "private":
            prompt = build_private_response_prompt(input)
        else:
            prompt = build_public_speech_prompt(input)
        response = await provider.generate(
            [
                ChatMessage(
                    role="user",
                    speaker="god",
                    content=prompt,
                )
            ],
            discussion_style="meeting",
        )
        content = response.content.strip()
        if not content:
            raise ValueError("Werewolf agent returned empty speech.")
        return content

    @staticmethod
    def _parse_action(
        content: str,
        available_actions: list[str],
    ) -> WerewolfAgentAction:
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
