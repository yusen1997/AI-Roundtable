from app.memory.memory_models import AgentMemory, AgentMemoryCreate
from app.memory.memory_store import create_memory, delete_memory, list_memories


def save_agent_memory(user_id: int, payload: AgentMemoryCreate) -> AgentMemory:
    return create_memory(user_id, payload)


def get_agent_memories(user_id: int, agent_name: str | None = None) -> list[AgentMemory]:
    return list_memories(user_id, agent_name)


def remove_agent_memory(user_id: int, memory_id: int) -> bool:
    return delete_memory(user_id, memory_id)


def build_memory_prompt(user_id: int | None, agent_name: str) -> str:
    if user_id is None:
        return ""
    memories = get_agent_memories(user_id, agent_name)
    if not memories:
        return ""
    lines = [
        "Relevant memories:",
        "相关长期记忆：",
    ]
    for memory in memories[:8]:
        lines.append(f"- [{memory.memory_type}] {memory.content}")
    return "\n".join(lines)


def inject_memories_into_system_prompt(
    system_prompt: str,
    *,
    user_id: int | None,
    agent_name: str,
) -> str:
    memory_prompt = build_memory_prompt(user_id, agent_name)
    if not memory_prompt:
        return system_prompt
    return f"{system_prompt}\n\n{memory_prompt}"
