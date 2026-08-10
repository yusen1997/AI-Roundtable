import json
from contextlib import closing

from app.database.database import get_connection, initialize_database
from app.models.session import RoundSummary, Session, SessionMessage, utc_now


def create_session(session: Session) -> Session:
    initialize_database()
    timestamp = session.created_at.isoformat()
    with closing(get_connection()) as connection:
        with connection:
            connection.execute("DELETE FROM sessions WHERE id = ?", (session.id,))
            connection.execute(
            """
            INSERT INTO sessions (
                id, mode, topic, participants, summary, round_summaries,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session.id,
                session.mode,
                session.title,
                json.dumps(session.participants, ensure_ascii=False),
                session.summary,
                json.dumps(
                    [summary.model_dump(mode="json") for summary in session.round_summaries],
                    ensure_ascii=False,
                ),
                timestamp,
                timestamp,
            ),
            )
    return session


def get_session(session_id: str) -> Session | None:
    initialize_database()
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT * FROM sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
    if row is None:
        return None
    return Session(
        id=row["id"],
        mode=row["mode"],
        title=row["topic"],
        participants=json.loads(row["participants"]),
        summary=row["summary"],
        round_summaries=json.loads(row["round_summaries"] or "[]"),
        created_at=row["created_at"],
    )


def save_session_summary(session_id: str, summary: str) -> None:
    initialize_database()
    with closing(get_connection()) as connection:
        with connection:
            updated = connection.execute(
                "UPDATE sessions SET summary = ?, updated_at = ? WHERE id = ?",
                (summary, utc_now().isoformat(), session_id),
            )
            if updated.rowcount == 0:
                raise ValueError("Session not found.\n未找到该会话。")


def save_round_summary(session_id: str, summary: RoundSummary) -> None:
    session = get_session(session_id)
    if session is None:
        raise ValueError("Session not found.\n未找到该会话。")
    summaries = [
        item for item in session.round_summaries
        if item.round_number != summary.round_number
    ]
    summaries.append(summary)
    summaries.sort(key=lambda item: item.round_number)
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                UPDATE sessions
                SET summary = ?, round_summaries = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    summary.content,
                    json.dumps(
                        [item.model_dump(mode="json") for item in summaries],
                        ensure_ascii=False,
                    ),
                    utc_now().isoformat(),
                    session_id,
                ),
            )


def save_message(message: SessionMessage) -> SessionMessage:
    initialize_database()
    if get_session(message.session_id) is None:
        raise ValueError(
            "Session not found.\n"
            "未找到该会话。"
        )

    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
            """
            INSERT INTO messages (
                session_id, role, speaker, content, message_type,
                mentions, round_number, truncated, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message.session_id,
                message.role,
                message.speaker,
                message.content,
                message.message_type,
                json.dumps(message.mentions, ensure_ascii=False)
                if message.mentions is not None else None,
                message.round_number,
                int(message.truncated),
                message.timestamp.isoformat(),
            ),
            )
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (utc_now().isoformat(), message.session_id),
            )
    return message


def get_messages(session_id: str) -> list[SessionMessage]:
    initialize_database()
    with closing(get_connection()) as connection:
        rows = connection.execute(
            "SELECT * FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
    return [
        SessionMessage(
            session_id=row["session_id"],
            role=row["role"],
            speaker=row["speaker"],
            content=row["content"],
            message_type=row["message_type"],
            mentions=json.loads(row["mentions"]) if row["mentions"] else None,
            round_number=row["round_number"],
            truncated=bool(row["truncated"]),
            timestamp=row["created_at"],
        )
        for row in rows
    ]
