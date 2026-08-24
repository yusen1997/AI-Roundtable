from datetime import datetime, timezone

from app.database.database import get_connection, initialize_database
from app.memory.memory_models import AgentMemory, AgentMemoryCreate


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_memory(row) -> AgentMemory:
    return AgentMemory(
        id=row["id"],
        user_id=row["user_id"],
        agent_name=row["agent_name"],
        memory_type=row["memory_type"],
        content=row["content"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def create_memory(user_id: int, payload: AgentMemoryCreate) -> AgentMemory:
    initialize_database()
    now = _now_iso()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO agent_memories (
                user_id, agent_name, memory_type, content, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                payload.agent_name.strip(),
                payload.memory_type,
                payload.content.strip(),
                now,
                now,
            ),
        )
        connection.commit()
        memory = get_memory(user_id, cursor.lastrowid)
        if memory is None:
            raise RuntimeError("Created memory could not be loaded.")
        return memory


def get_memory(user_id: int, memory_id: int) -> AgentMemory | None:
    initialize_database()
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT * FROM agent_memories
            WHERE user_id = ? AND id = ?
            """,
            (user_id, memory_id),
        ).fetchone()
    return _row_to_memory(row) if row else None


def list_memories(user_id: int, agent_name: str | None = None) -> list[AgentMemory]:
    initialize_database()
    with get_connection() as connection:
        if agent_name:
            rows = connection.execute(
                """
                SELECT * FROM agent_memories
                WHERE user_id = ? AND agent_name IN (?, 'global')
                ORDER BY updated_at DESC, id DESC
                """,
                (user_id, agent_name),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT * FROM agent_memories
                WHERE user_id = ?
                ORDER BY updated_at DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
    return [_row_to_memory(row) for row in rows]


def delete_memory(user_id: int, memory_id: int) -> bool:
    initialize_database()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            DELETE FROM agent_memories
            WHERE user_id = ? AND id = ?
            """,
            (user_id, memory_id),
        )
        connection.commit()
        return cursor.rowcount > 0
