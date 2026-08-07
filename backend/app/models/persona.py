from pydantic import BaseModel, Field


class PersonaConfig(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=100)
    role: str = Field(default="AI Participant", min_length=1, max_length=200)
    personality: str = Field(
        default="General AI assistant",
        min_length=1,
        max_length=1000,
    )
    system_prompt: str = Field(default="", max_length=4000)
    description: str = Field(default="", max_length=1000)

    def provider_system_prompt(self) -> str:
        parts = [
            f"Name: {self.name}",
            f"Role: {self.role}",
            f"Personality: {self.personality}",
        ]
        if self.description:
            parts.append(f"Description: {self.description}")
        if self.system_prompt:
            parts.extend(["", self.system_prompt])
        return "\n".join(parts)
