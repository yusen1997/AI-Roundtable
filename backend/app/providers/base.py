from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator

from app.models.chat import ChatMessage



class AIProvider(ABC):
    """
    Base class for all AI providers.
    """

    name: str
    role: str



    @abstractmethod
    async def generate(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> ChatMessage:
        """
        Generate one assistant response.

        discussion_style controls how the AI
        participates in the discussion.

        Examples:
        - meeting
        - debate
        - brainstorm
        """

        raise NotImplementedError



    async def generate_stream(
        self,
        messages: list[ChatMessage],
        discussion_style: str = "meeting",
    ) -> AsyncGenerator[ChatMessage, None]:
        """
        Stream assistant responses.

        Default implementation:
        fallback to normal generation.

        Future providers can override this
        method to support real token-level streaming.
        """

        response = await self.generate(
            messages,
            discussion_style=discussion_style,
        )


        yield response
