from contextlib import closing

from app.database.database import get_connection, initialize_database
from app.models.session import utc_now
from app.models.user import User


def create_user(username: str, password_hash: str, email: str | None = None) -> User:
    initialize_database()
    created_at = utc_now().isoformat()
    with closing(get_connection()) as connection:
        with connection:
            cursor = connection.execute(
                "INSERT INTO users (username, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (username, email, password_hash, created_at),
            )
            user_id = cursor.lastrowid
    return User(id=user_id, username=username, email=email, password_hash=password_hash, created_at=created_at)


def get_user_by_username(username: str) -> User | None:
    initialize_database()
    with closing(get_connection()) as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE", (username,)
        ).fetchone()
    return User.model_validate(dict(row)) if row else None


def get_user_by_id(user_id: int) -> User | None:
    initialize_database()
    with closing(get_connection()) as connection:
        row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return User.model_validate(dict(row)) if row else None
