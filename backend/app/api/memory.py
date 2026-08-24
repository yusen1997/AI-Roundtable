from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.dependencies import get_current_user
from app.memory.memory_models import AgentMemoryCreate, AgentMemoryResponse
from app.memory.memory_service import (
    get_agent_memories,
    remove_agent_memory,
    save_agent_memory,
)
from app.models.user import User


router = APIRouter(
    prefix="/api/memory",
    tags=["Agent Memory"],
)


@router.post("", response_model=AgentMemoryResponse, status_code=status.HTTP_201_CREATED)
async def create_agent_memory(
    request: AgentMemoryCreate,
    current_user: User = Depends(get_current_user),
):
    return save_agent_memory(current_user.id, request)


@router.get("/{agent_name}", response_model=list[AgentMemoryResponse])
async def list_agent_memories(
    agent_name: str,
    current_user: User = Depends(get_current_user),
):
    return get_agent_memories(current_user.id, agent_name)


@router.get("", response_model=list[AgentMemoryResponse])
async def list_all_agent_memories(
    current_user: User = Depends(get_current_user),
):
    return get_agent_memories(current_user.id)


@router.delete("/{memory_id}")
async def delete_agent_memory(
    memory_id: int,
    current_user: User = Depends(get_current_user),
):
    if not remove_agent_memory(current_user.id, memory_id):
        raise HTTPException(
            status_code=404,
            detail="Memory not found.\n未找到该记忆。",
        )
    return {"message": "memory deleted"}
