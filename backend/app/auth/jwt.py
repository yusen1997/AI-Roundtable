import os
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
try:
    from jose import JWTError, jwt
except ImportError:  # Local fallback when optional dependencies are not installed.
    class JWTError(Exception):
        pass

    class _HS256JWT:
        @staticmethod
        def _encode_part(value: dict) -> str:
            raw = json.dumps(value, separators=(",", ":"), default=lambda item: int(item.timestamp())).encode()
            return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

        @staticmethod
        def _decode_part(value: str) -> dict:
            padded = value + "=" * (-len(value) % 4)
            return json.loads(base64.urlsafe_b64decode(padded).decode())

        def encode(self, payload: dict, secret: str, algorithm: str) -> str:
            if algorithm != "HS256":
                raise JWTError("Unsupported JWT algorithm")
            header = self._encode_part({"alg": "HS256", "typ": "JWT"})
            body = self._encode_part(payload)
            signature = hmac.new(secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
            encoded_signature = base64.urlsafe_b64encode(signature).rstrip(b"=").decode()
            return f"{header}.{body}.{encoded_signature}"

        def decode(self, token: str, secret: str, algorithms: list[str]) -> dict:
            if "HS256" not in algorithms:
                raise JWTError("Unsupported JWT algorithm")
            try:
                header, body, signature = token.split(".")
                expected = hmac.new(secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
                supplied = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
                if not hmac.compare_digest(expected, supplied):
                    raise JWTError("Invalid signature")
                payload = self._decode_part(body)
                if int(payload.get("exp", 0)) <= int(datetime.now(timezone.utc).timestamp()):
                    raise JWTError("Token expired")
                return payload
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                raise JWTError("Invalid token") from error

    jwt = _HS256JWT()


load_dotenv(Path(__file__).resolve().parents[2] / ".env")
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "change-this-development-secret")
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "10080"))


def create_access_token(user_id: int) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": str(user_id), "exp": expires_at},
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> int:
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        subject = payload.get("sub")
        if subject is None:
            raise ValueError("Token subject is missing.")
        return int(subject)
    except (JWTError, TypeError, ValueError) as error:
        raise ValueError("Invalid or expired access token. / 访问令牌无效或已过期。") from error
