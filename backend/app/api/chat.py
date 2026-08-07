from fastapi import APIRouter

from app.models.chat import ChatMessage, ChatRequest, ChatResponse
from app.providers.fake import FakeProvider


router = APIRouter(
    prefix="/api/chat",
    tags=["Chat"],
)


provider = FakeProvider(
    name="fake-gpt",
    role="general assistant",
    personality="helpful and structured",
    system_prompt=(
        "Answer the user's request clearly and provide "
        "well-structured reasoning.\n"
        "请清晰回答用户请求，并提供结构良好的推理。"
    ),
    delay_seconds=0.5,
)


@router.post(
    "/fake",
    response_model=ChatResponse,
)
async def fake_chat(
    request: ChatRequest,
) -> ChatResponse:
    messages = [
        ChatMessage(
            role="user",
            speaker="user",
            content=request.message,
        )
    ]

    reply = await provider.generate(messages)

    return ChatResponse(
        provider=provider.name,
        message=reply,
    )
