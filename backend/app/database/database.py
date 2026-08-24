import os
import sqlite3
from contextlib import closing
from pathlib import Path


DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[2] / "data" / "roundtable.db"


def database_path() -> Path:
    configured = os.getenv("AI_ROUNDTABLE_DB_PATH")
    return Path(configured) if configured else DEFAULT_DATABASE_PATH


def get_connection() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database() -> None:
    with closing(get_connection()) as connection:
        with connection:
            connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                topic TEXT NOT NULL,
                participants TEXT NOT NULL DEFAULT '[]',
                round_summaries TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                speaker TEXT NOT NULL,
                content TEXT NOT NULL,
                message_type TEXT,
                mentions TEXT,
                round_number INTEGER,
                truncated INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session_id
            ON messages(session_id, id);

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                email TEXT COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL COLLATE NOCASE,
                encrypted_key TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE (user_id, provider)
            );

            CREATE INDEX IF NOT EXISTS idx_user_api_keys_user_id
            ON user_api_keys(user_id);

            CREATE TABLE IF NOT EXISTS user_custom_models (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL,
                provider_type TEXT NOT NULL DEFAULT 'openai_compatible',
                base_url TEXT NOT NULL,
                model_id TEXT NOT NULL,
                encrypted_api_key TEXT,
                icon_type TEXT NOT NULL DEFAULT 'initial',
                icon_value TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                supports_streaming INTEGER NOT NULL DEFAULT 1,
                temperature_mode TEXT NOT NULL DEFAULT 'configurable',
                temperature_value REAL NOT NULL DEFAULT 0.7,
                token_parameter TEXT NOT NULL DEFAULT 'max_tokens',
                supports_system_prompt INTEGER NOT NULL DEFAULT 1,
                is_enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_test_status TEXT,
                last_test_message TEXT,
                last_tested_at TEXT,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE (user_id, display_name)
            );

            CREATE INDEX IF NOT EXISTS idx_user_custom_models_user_id
            ON user_custom_models(user_id);

            CREATE TABLE IF NOT EXISTS agent_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                agent_name TEXT NOT NULL COLLATE NOCASE,
                memory_type TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_agent_memories_user_agent
            ON agent_memories(user_id, agent_name);
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(sessions)")
            }
            if "summary" not in columns:
                connection.execute("ALTER TABLE sessions ADD COLUMN summary TEXT")
            if "round_summaries" not in columns:
                connection.execute(
                    "ALTER TABLE sessions ADD COLUMN round_summaries TEXT NOT NULL DEFAULT '[]'"
                )
            message_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(messages)")
            }
            if "truncated" not in message_columns:
                connection.execute(
                    "ALTER TABLE messages ADD COLUMN truncated INTEGER NOT NULL DEFAULT 0"
                )
