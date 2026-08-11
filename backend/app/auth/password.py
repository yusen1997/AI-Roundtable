try:
    from passlib.context import CryptContext
except ImportError:  # Local fallback when optional dependencies are not installed.
    CryptContext = None

if CryptContext is not None:
    password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
else:
    import bcrypt


def hash_password(password: str) -> str:
    if CryptContext is not None:
        return password_context.hash(password)
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if CryptContext is not None:
        return password_context.verify(password, password_hash)
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False
