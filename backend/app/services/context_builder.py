from app.models.chat import ChatMessage
from app.models.session import Session


MAX_CONTEXT_CHARS = 24000


def estimate_context_tokens(messages: list[ChatMessage]) -> int:
    return sum(len(message.content) for message in messages) // 4


def build_context(
    session: Session,
    current_messages: list[ChatMessage],
    *,
    original_topic: str | None = None,
    max_chars: int = MAX_CONTEXT_CHARS,
) -> list[ChatMessage]:
    """Build topic + rolling summary + bounded current-round context."""

    topic = original_topic or session.title
    protected = [
        ChatMessage(
            role="user",
            speaker="user",
            content=f"Original topic / 原始主题：\n{topic}",
            round_number=0,
        )
    ]
    if session.summary:
        protected.append(ChatMessage(
            role="user",
            speaker="moderator-summary",
            content=f"Previous moderator summary / 上一轮主持人总结：\n{session.summary}",
        ))

    protected_chars = sum(len(message.content) for message in protected)
    remaining = max(0, max_chars - protected_chars)
    selected: list[ChatMessage] = []
    used = 0
    for message in reversed(current_messages):
        size = len(message.content)
        if selected and used + size > remaining:
            break
        if not selected and size > remaining:
            selected.append(message.model_copy(update={
                "content": message.content[-remaining:] if remaining else message.content[-1000:]
            }))
            break
        selected.append(message)
        used += size

    return [*protected, *reversed(selected)]
