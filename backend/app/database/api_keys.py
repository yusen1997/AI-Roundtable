from contextlib import closing

from app.database.database import get_connection, initialize_database
from app.models.api_key import APIKeyRecord, SupportedProvider
from app.models.session import utc_now
from app.security.encryption import encrypt_key


def _record(row) -> APIKeyRecord | None:
    return APIKeyRecord.model_validate(dict(row)) if row else None


def create_or_update_api_key(
    user_id: int,
    provider: SupportedProvider,
    api_key: str,
) -> APIKeyRecord:
    initialize_database()
    timestamp = utc_now().isoformat()
    encrypted_key = encrypt_key(api_key)
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                INSERT INTO user_api_keys (
                    user_id, provider, encrypted_key, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, provider) DO UPDATE SET
                    encrypted_key = excluded.encrypted_key,
                    updated_at = excluded.updated_at
                """,
                (user_id, provider, encrypted_key, timestamp, timestamp),
            )
            row = connection.execute(
                "SELECT * FROM user_api_keys WHERE user_id = ? AND provider = ?",
                (user_id, provider),
            ).fetchone()
    return _record(row)


def get_user_api_keys(user_id: int) -> list[APIKeyRecord]:
    initialize_database()
    with closing(get_connection()) as connection:
        rows = connection.execute(
            "SELECT * FROM user_api_keys WHERE user_id = ? ORDER BY provider",
            (user_id,),
        ).fetchall()
    return [APIKeyRecord.model_validate(dict(row)) for row in rows]


def get_user_provider_key(
    user_id: int,
    provider: SupportedProvider,
) -> APIKeyRecord | None:
    initialize_database()
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT * FROM user_api_keys WHERE user_id = ? AND provider = ?",
            (user_id, provider),
        ).fetchone()
    return _record(row)


def delete_api_key(user_id: int, provider: SupportedProvider) -> bool:
    initialize_database()
    with closing(get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                "DELETE FROM user_api_keys WHERE user_id = ? AND provider = ?",
                (user_id, provider),
            )
    return cursor.rowcount > 0
