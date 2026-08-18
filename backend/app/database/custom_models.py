from contextlib import closing

from app.database.database import get_connection, initialize_database
from app.models.custom_model import (
    CustomModelCreate,
    CustomModelRecord,
    CustomModelUpdate,
)
from app.models.session import utc_now
from app.security.encryption import encrypt_key


def _record(row) -> CustomModelRecord | None:
    return CustomModelRecord.model_validate(dict(row)) if row else None


def create_custom_model(user_id: int, payload: CustomModelCreate) -> CustomModelRecord:
    initialize_database()
    timestamp = utc_now().isoformat()
    encrypted_key = encrypt_key(payload.api_key) if payload.api_key else None
    with closing(get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                """
                INSERT INTO user_custom_models (
                    user_id, display_name, provider_type, base_url, model_id,
                    encrypted_api_key, icon_type, icon_value, description,
                    supports_streaming, temperature_mode, temperature_value,
                    token_parameter, supports_system_prompt, is_enabled,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    payload.display_name,
                    payload.provider_type,
                    payload.base_url,
                    payload.model_id,
                    encrypted_key,
                    payload.icon_type,
                    payload.icon_value,
                    payload.description,
                    int(payload.supports_streaming),
                    payload.temperature_mode,
                    payload.temperature_value,
                    payload.token_parameter,
                    int(payload.supports_system_prompt),
                    int(payload.is_enabled),
                    timestamp,
                    timestamp,
                ),
            )
            row = connection.execute(
                "SELECT * FROM user_custom_models WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
    return _record(row)


def list_custom_models(user_id: int) -> list[CustomModelRecord]:
    initialize_database()
    with closing(get_connection()) as connection:
        rows = connection.execute(
            """
            SELECT * FROM user_custom_models
            WHERE user_id = ?
            ORDER BY display_name COLLATE NOCASE
            """,
            (user_id,),
        ).fetchall()
    return [CustomModelRecord.model_validate(dict(row)) for row in rows]


def get_custom_model(user_id: int, model_id: int) -> CustomModelRecord | None:
    initialize_database()
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT * FROM user_custom_models WHERE user_id = ? AND id = ?",
            (user_id, model_id),
        ).fetchone()
    return _record(row)


def get_custom_model_by_id(model_id: int) -> CustomModelRecord | None:
    initialize_database()
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT * FROM user_custom_models WHERE id = ?",
            (model_id,),
        ).fetchone()
    return _record(row)


def update_custom_model(
    user_id: int,
    model_id: int,
    payload: CustomModelUpdate,
) -> CustomModelRecord | None:
    current = get_custom_model(user_id, model_id)
    if current is None:
        return None

    data = payload.model_dump(exclude_unset=True)
    if not data:
        return current

    assignments = []
    values = []
    column_map = {
        "display_name": "display_name",
        "base_url": "base_url",
        "model_id": "model_id",
        "description": "description",
        "icon_type": "icon_type",
        "icon_value": "icon_value",
        "supports_streaming": "supports_streaming",
        "temperature_mode": "temperature_mode",
        "temperature_value": "temperature_value",
        "token_parameter": "token_parameter",
        "supports_system_prompt": "supports_system_prompt",
        "is_enabled": "is_enabled",
    }

    for key, column in column_map.items():
        if key not in data:
            continue
        value = data[key]
        if isinstance(value, bool):
            value = int(value)
        assignments.append(f"{column} = ?")
        values.append(value)

    if "api_key" in data and data["api_key"]:
        assignments.append("encrypted_api_key = ?")
        values.append(encrypt_key(data["api_key"]))
    elif data.get("no_api_key_required") is True:
        assignments.append("encrypted_api_key = NULL")

    assignments.append("updated_at = ?")
    values.append(utc_now().isoformat())
    values.extend([user_id, model_id])

    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                f"""
                UPDATE user_custom_models
                SET {", ".join(assignments)}
                WHERE user_id = ? AND id = ?
                """,
                tuple(values),
            )
            row = connection.execute(
                "SELECT * FROM user_custom_models WHERE user_id = ? AND id = ?",
                (user_id, model_id),
            ).fetchone()
    return _record(row)


def delete_custom_model(user_id: int, model_id: int) -> bool:
    initialize_database()
    with closing(get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                "DELETE FROM user_custom_models WHERE user_id = ? AND id = ?",
                (user_id, model_id),
            )
    return cursor.rowcount > 0


def update_custom_model_test_status(
    user_id: int,
    model_id: int,
    *,
    status: str,
    message: str,
) -> None:
    initialize_database()
    timestamp = utc_now().isoformat()
    with closing(get_connection()) as connection:
        with connection:
            connection.execute(
                """
                UPDATE user_custom_models
                SET last_test_status = ?, last_test_message = ?,
                    last_tested_at = ?, updated_at = ?
                WHERE user_id = ? AND id = ?
                """,
                (status, message, timestamp, timestamp, user_id, model_id),
            )
