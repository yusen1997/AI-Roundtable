from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.persona import PersonaConfig
from app.personas.templates import PersonaType


MessageRole = Literal[
    "system",
    "user",
    "assistant",
]


TurnStatus = Literal[
    "pending",
    "generating",
    "completed",
    "failed",
    "timed_out",
]


DiscussionStyle = Literal[
    "meeting",
    "debate",
    "brainstorm",
]
ResponseLength = Literal["short", "normal", "detailed"]


DEFAULT_SYSTEM_PROMPT = (
    "You are participating in a multi-agent discussion.\n"
    "你正在参与多AI讨论。\n"
    "Analyze other participants' opinions carefully.\n"
    "请认真分析其他参与者观点。\n"
    "Provide clear reasoning and add new insights.\n"
    "提供清晰推理，并提出新的洞见。"
)



class ParticipantConfig(BaseModel):

    model: str = Field(
        min_length=1,
        description="Model identifier.\n模型标识符。",
    )


    system_prompt: str | None = Field(
        default=DEFAULT_SYSTEM_PROMPT,
        min_length=1,
        max_length=4000,
        description="Custom system prompt.\n自定义系统提示词。",
    )


    temperature: float | None = Field(
        default=0.7,
        ge=0.0,
        le=2.0,
        description="Sampling temperature from 0.0 to 2.0.\n采样温度，范围0.0至2.0。",
    )

    persona: PersonaConfig | None = None
    persona_type: PersonaType = "analyst"
    custom_instruction: str | None = Field(
        default=None,
        max_length=500,
        description=(
            "Optional short addition to the selected Persona template.\n"
            "Persona模板的可选简短补充指令。"
        ),
    )

    @field_validator("persona_type", mode="before")
    @classmethod
    def normalize_legacy_persona_type(cls, value):
        # Requests created before Persona templates used `participant`.
        return "analyst" if value in (None, "participant") else value

    def resolved_persona(self, display_name: str | None = None) -> PersonaConfig:
        if self.persona is not None:
            return self.persona
        return PersonaConfig(
            name=display_name or self.model,
            model=self.model,
            role="AI Participant",
            personality="General AI assistant",
            system_prompt=self.system_prompt or DEFAULT_SYSTEM_PROMPT,
            description="",
        )



class ChatMessage(BaseModel):

    role: MessageRole


    content: str = Field(
        min_length=1
    )


    speaker: str | None = None


    round_number: int | None = None




class ChatRequest(BaseModel):

    message: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "The message sent by the user.\n"
            "用户发送的消息。"
        ),
    )




class ChatResponse(BaseModel):

    provider: str

    message: ChatMessage




class RoundtableRequest(BaseModel):

    topic: str = Field(
        min_length=1,
        max_length=4000,
        description=(
            "The topic discussed by "
            "the AI participants.\n"
            "AI参与者讨论的主题。"
        ),
    )


    discussion_style: DiscussionStyle = Field(
        default="meeting",
        description=(
            "Discussion style: "
            "meeting, debate, or brainstorm.\n"
            "讨论模式：会议、辩论或头脑风暴。"
        ),
    )

    response_length: ResponseLength = Field(
        default="normal",
        description="Response length preset.\n回答长度预设。",
    )

    rounds: int = Field(
        default=2,
        ge=1,
        le=10,
        description=(
            "The number of discussion rounds.\n"
            "讨论轮数。"
        ),
    )


    participants: list[ParticipantConfig] = Field(
        min_length=1,
        description=(
            "AI participants involved "
            "in the discussion.\n"
            "参与讨论的AI模型。"
        ),
    )

    @model_validator(mode="after")
    def validate_single_moderator(self):
        moderator_count = sum(
            participant.persona_type == "moderator"
            for participant in self.participants
        )
        if moderator_count > 1:
            raise ValueError(
                "Only one moderator is allowed per discussion.\n"
                "每场讨论只能有一个主持人。"
            )
        return self




class RoundtableTurn(BaseModel):

    round_number: int


    speaker: str


    status: TurnStatus


    message: ChatMessage | None = None


    error: str | None = None




class RoundtableResponse(BaseModel):

    discussion_id: str


    topic: str


    rounds: int


    turns: list[RoundtableTurn]
