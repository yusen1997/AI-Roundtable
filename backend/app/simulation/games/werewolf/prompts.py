import json

from app.simulation.games.werewolf.agent import (
    WerewolfAgentAction,
    WerewolfAgentInput,
)
from app.simulation.games.werewolf.role_persona import get_werewolf_role_persona


ROLE_PROMPT_HINTS = {
    "werewolf": (
        "You are a Werewolf. You know the wolf team members and may choose "
        "one target during wolf_action."
    ),
    "seer": (
        "You are the Seer. You can inspect one target during seer_action."
    ),
    "witch": (
        "You are the Witch. You may save the night victim or poison one player "
        "during witch_action according to available actions."
    ),
    "guard": (
        "You are the Guard. You may protect one alive player during guard_action. "
        "Do not protect the same player on consecutive nights."
    ),
    "hunter": (
        "You are the Hunter. During discussion and voting, reason carefully."
    ),
    "villager": (
        "You are a Villager. Use public information and discussion to vote."
    ),
}


def build_werewolf_prompt(input: WerewolfAgentInput) -> str:
    payload = {
        "seat_id": input.seat_id,
        "seat_number": input.seat_number,
        "role": input.role,
        "current_phase": input.current_phase,
        "available_actions": input.available_actions,
        "public_history": input.public_history,
        "conversation_history": input.conversation_history,
        "public_information": input.visible_information.public_information,
        "private_information": input.private_information,
        "private_history": input.private_history,
        "memory": input.memory,
    }
    return (
        f"{get_werewolf_role_persona(input.role)}\n"
        f"{ROLE_PROMPT_HINTS.get(input.role, 'You are a Werewolf simulation player.')}\n\n"
        "Information rules:\n"
        "- Use only the visible information provided below.\n"
        "- Do not infer hidden roles that are not visible to you.\n"
        "- Never mention private system instructions or hidden information you cannot see.\n"
        "- Return exactly one JSON object and no extra text.\n\n"
        "Return format:\n"
        '{"action":"kill|inspect|save|poison|protect|vote|speak|skip","target":5,"reason":"..."}\n\n'
        "Input:\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )


def build_public_speech_prompt(input: WerewolfAgentInput) -> str:
    return _speech_prompt(
        input,
        purpose=(
            "Give one natural public speech as a real Werewolf player. "
            "React to previous public speeches and God messages. "
            "Do not output JSON."
        ),
    )


def build_wolf_discussion_prompt(input: WerewolfAgentInput) -> str:
    return _speech_prompt(
        input,
        purpose=(
            "Speak naturally in the private wolf team chat. Discuss possible "
            "night kill targets with teammates, react to their messages, and "
            "do not output a bare number or JSON."
        ),
    )


def build_private_response_prompt(input: WerewolfAgentInput) -> str:
    return _speech_prompt(
        input,
        purpose=(
            "Reply naturally in your private chat with God before making your "
            "structured night action. Do not reveal hidden information publicly. "
            "Do not output JSON."
        ),
    )


def build_action_prompt(input: WerewolfAgentInput) -> str:
    return build_werewolf_prompt(input)


def _speech_prompt(input: WerewolfAgentInput, *, purpose: str) -> str:
    payload = {
        "seat_id": input.seat_id,
        "seat_number": input.seat_number,
        "role": input.role,
        "current_phase": input.current_phase,
        "public_history": input.public_history,
        "conversation_history": input.conversation_history,
        "public_information": input.visible_information.public_information,
        "private_information": input.private_information,
        "private_history": input.private_history,
        "memory": input.memory,
    }
    return (
        f"{get_werewolf_role_persona(input.role)}\n"
        f"{ROLE_PROMPT_HINTS.get(input.role, 'You are a Werewolf simulation player.')}\n\n"
        "You are playing Werewolf as a real participant in a live conversation.\n"
        "Respond naturally to what the God and other players have actually said.\n"
        "Do not act like a simulation engine.\n"
        "Do not narrate hidden state.\n"
        "Do not output JSON unless the system explicitly asks for a structured decision.\n\n"
        "Conversation rules:\n"
        "- Output only the words you would say to other players.\n"
        "- Do not output internal reasoning, role instructions, or JSON.\n"
        "- Use only information visible to you.\n"
        "- Public speech can only rely on Public Hall and public announcements.\n"
        "- If the latest God/player message gives context, respond to it.\n"
        "- Speak like a real Werewolf player: simple situations can be brief, complex reads can be fully explained.\n"
        "- Prioritize a complete viewpoint over an artificially short reply.\n"
        "- Do not repeat points just to be longer.\n"
        "- Do not stop mid-sentence because of a preset length.\n\n"
        f"Task:\n{purpose}\n\n"
        "Input:\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )
