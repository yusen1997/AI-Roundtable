import asyncio

from app.models.chat import ChatMessage
from app.providers.base import AIProvider


class FakeProvider(AIProvider):
    """A configurable fake AI agent used for development and testing."""

    def __init__(
        self,
        name: str,
        role: str,
        personality: str,
        system_prompt: str,
        delay_seconds: float = 0.5,
    ) -> None:
        self.name = name
        self.role = role
        self.personality = personality
        self.system_prompt = system_prompt
        self.delay_seconds = delay_seconds

    async def generate(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:
        await asyncio.sleep(self.delay_seconds)

        topic = self._get_topic(messages)
        latest_other_message = self._get_latest_other_message(messages)

        response_content = self._build_response(
            topic=topic,
            latest_other_message=latest_other_message,
        )

        return ChatMessage(
            role="assistant",
            speaker=self.name,
            content=response_content,
        )

    def _get_topic(
        self,
        messages: list[ChatMessage],
    ) -> str:
        for message in messages:
            if message.role == "user":
                return message.content

        return "the current discussion topic / 当前讨论主题"

    def _get_latest_other_message(
        self,
        messages: list[ChatMessage],
    ) -> ChatMessage | None:
        for message in reversed(messages):
            if (
                message.role == "assistant"
                and message.speaker != self.name
                and message.speaker != "moderator"
            ):
                return message

        return None

    def _build_response(
        self,
        topic: str,
        latest_other_message: ChatMessage | None,
    ) -> str:
        if self.role == "technical architect":
            return self._build_technical_response(
                topic=topic,
                latest_other_message=latest_other_message,
            )

        if self.role == "risk analyst":
            return self._build_risk_response(
                topic=topic,
                latest_other_message=latest_other_message,
            )

        return (
            f"As {self.name}, I am considering the topic: {topic}. "
            f"My response follows a {self.personality} approach.\n"
            f"作为{self.name}，我正在思考该主题，并采用"
            f"{self.personality}的方式进行回应。"
        )

    def _build_technical_response(
        self,
        topic: str,
        latest_other_message: ChatMessage | None,
    ) -> str:
        response = (
            f"From a technical perspective, the question is whether "
            f"{topic.rstrip('?')} can be implemented reliably and at scale. "
            f"AI could improve speed and consistency, but it should initially "
            f"operate as an assistant rather than as the sole decision-maker. "
            f"A practical system would combine automated evaluation, clear "
            f"grading rubrics, confidence scores, and human review for "
            f"uncertain cases."
            f"\n从技术角度看，应以可靠性和可扩展性为前提，"
            f"结合明确规则、置信度和人工复核进行受控部署。"
        )

        if latest_other_message is not None:
            response += (
                f" I also recognise the concerns raised by "
                f"{latest_other_message.speaker}, but those risks can be "
                f"reduced through testing, audit logs, and controlled rollout."
            )

        return response

    def _build_risk_response(
        self,
        topic: str,
        latest_other_message: ChatMessage | None,
    ) -> str:
        response = (
            f"The main concern with {topic.rstrip('?')} is that apparent "
            f"consistency does not guarantee fairness or accuracy. "
            f"AI systems may misunderstand creative work, reproduce bias, "
            f"or give confident but incorrect evaluations. Students must also "
            f"have a transparent appeal process, and universities should not "
            f"allow an automated system to make irreversible decisions alone."
            f"\n主要风险在于表面一致并不等于公平准确，"
            f"自动化系统不应独立作出不可逆决定。"
        )

        if latest_other_message is not None:
            response += (
                f" In response to {latest_other_message.speaker}, technical "
                f"safeguards are useful, but they do not completely solve "
                f"accountability and ethical problems."
            )

        return response
