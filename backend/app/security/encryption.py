import base64
import hashlib
import os


def _secret() -> str:
    secret = os.getenv("API_KEY_ENCRYPTION_SECRET", "").strip()
    if not secret or secret == "your_secret_here":
        raise RuntimeError(
            "API_KEY_ENCRYPTION_SECRET must be configured. / 必须配置 API Key 加密密钥。"
        )
    return secret


def _derived_key() -> bytes:
    return hashlib.sha256(_secret().encode("utf-8")).digest()


def encrypt_key(api_key: str) -> str:
    try:
        from cryptography.fernet import Fernet

        fernet_key = base64.urlsafe_b64encode(_derived_key())
        encrypted = Fernet(fernet_key).encrypt(api_key.encode("utf-8")).decode("ascii")
        return f"fernet:{encrypted}"
    except ImportError:
        from Crypto.Cipher import AES

        cipher = AES.new(_derived_key(), AES.MODE_GCM)
        ciphertext, tag = cipher.encrypt_and_digest(api_key.encode("utf-8"))
        payload = cipher.nonce + tag + ciphertext
        return "aesgcm:" + base64.urlsafe_b64encode(payload).decode("ascii")


def decrypt_key(encrypted_key: str) -> str:
    if encrypted_key.startswith("fernet:"):
        try:
            from cryptography.fernet import Fernet, InvalidToken
        except ImportError as error:
            raise RuntimeError("cryptography is required to decrypt this API key.") from error
        try:
            fernet_key = base64.urlsafe_b64encode(_derived_key())
            return Fernet(fernet_key).decrypt(
                encrypted_key.removeprefix("fernet:").encode("ascii")
            ).decode("utf-8")
        except InvalidToken as error:
            raise RuntimeError("Unable to decrypt the stored API key.") from error

    if encrypted_key.startswith("aesgcm:"):
        from Crypto.Cipher import AES

        payload = base64.urlsafe_b64decode(encrypted_key.removeprefix("aesgcm:"))
        nonce, tag, ciphertext = payload[:16], payload[16:32], payload[32:]
        cipher = AES.new(_derived_key(), AES.MODE_GCM, nonce=nonce)
        try:
            return cipher.decrypt_and_verify(ciphertext, tag).decode("utf-8")
        except ValueError as error:
            raise RuntimeError("Unable to decrypt the stored API key.") from error

    raise RuntimeError("Unsupported encrypted API key format.")
