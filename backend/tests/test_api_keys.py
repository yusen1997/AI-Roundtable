import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.database.api_keys import get_user_provider_key
from app.database.users import get_user_by_username
from app.models.chat import ParticipantConfig
from app.providers.credentials import resolve_provider_credentials
from app.providers.factory import create_provider
from app.security.encryption import decrypt_key
from main import app


class APIKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.previous_database_path = os.environ.get("AI_ROUNDTABLE_DB_PATH")
        cls.previous_secret = os.environ.get("API_KEY_ENCRYPTION_SECRET")
        os.environ["AI_ROUNDTABLE_DB_PATH"] = str(
            Path(cls.temp_directory.name) / "api-keys-test.db"
        )
        os.environ["API_KEY_ENCRYPTION_SECRET"] = "test-only-encryption-secret"
        cls.client = TestClient(app)
        cls.client.post(
            "/api/auth/register",
            json={"username": "keyuser", "password": "123456"},
        )
        login = cls.client.post(
            "/api/auth/login",
            json={"username": "keyuser", "password": "123456"},
        )
        cls.headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        cls.user = get_user_by_username("keyuser")

    @classmethod
    def tearDownClass(cls):
        if cls.previous_database_path is None:
            os.environ.pop("AI_ROUNDTABLE_DB_PATH", None)
        else:
            os.environ["AI_ROUNDTABLE_DB_PATH"] = cls.previous_database_path
        if cls.previous_secret is None:
            os.environ.pop("API_KEY_ENCRYPTION_SECRET", None)
        else:
            os.environ["API_KEY_ENCRYPTION_SECRET"] = cls.previous_secret
        cls.temp_directory.cleanup()

    def test_save_list_mask_and_delete_key(self):
        raw_key = "sk-123456789abcdef"
        response = self.client.post(
            "/api/api-keys",
            headers=self.headers,
            json={"provider": "deepseek", "api_key": raw_key},
        )
        self.assertEqual(response.status_code, 200)

        record = get_user_provider_key(self.user.id, "deepseek")
        self.assertIsNotNone(record)
        self.assertNotEqual(record.encrypted_key, raw_key)
        self.assertNotIn(raw_key, record.encrypted_key)
        self.assertEqual(decrypt_key(record.encrypted_key), raw_key)

        listed = self.client.get("/api/api-keys", headers=self.headers)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()[0]["provider"], "deepseek")
        self.assertNotIn(raw_key, listed.text)
        self.assertIn("****", listed.json()[0]["masked_key"])

        deleted = self.client.delete("/api/api-keys/deepseek", headers=self.headers)
        self.assertEqual(deleted.status_code, 200)
        self.assertIsNone(get_user_provider_key(self.user.id, "deepseek"))

    def test_factory_prefers_user_key_and_falls_back_to_environment(self):
        user_key = "sk-user-priority-key"
        self.client.post(
            "/api/api-keys",
            headers=self.headers,
            json={"provider": "deepseek", "api_key": user_key},
        )
        participant = ParticipantConfig(model="deepseek")

        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-server-fallback"}), patch(
            "app.providers.factory.OpenAICompatibleProvider"
        ) as provider_class:
            create_provider(participant, user_id=self.user.id)
            self.assertEqual(provider_class.call_args.kwargs["api_key"], user_key)

            create_provider(participant)
            self.assertEqual(
                provider_class.call_args.kwargs["api_key"], "sk-server-fallback"
            )

    def test_routes_require_authentication_and_reject_unknown_provider(self):
        self.assertEqual(self.client.get("/api/api-keys").status_code, 401)
        response = self.client.post(
            "/api/api-keys",
            headers=self.headers,
            json={"provider": "unknown", "api_key": "secret"},
        )
        self.assertEqual(response.status_code, 422)

    def test_new_provider_key_can_be_saved(self):
        response = self.client.post(
            "/api/api-keys",
            headers=self.headers,
            json={"provider": "openai", "api_key": "sk-openai-user-key"},
        )
        self.assertEqual(response.status_code, 200)

        record = get_user_provider_key(self.user.id, "openai")
        self.assertIsNotNone(record)
        self.assertEqual(decrypt_key(record.encrypted_key), "sk-openai-user-key")

    def test_minimax_identifier_saves_and_resolves_user_key(self):
        raw_key = "sk-cp-minimax-user-key-1234"
        response = self.client.post(
            "/api/api-keys",
            headers=self.headers,
            json={"provider": "MiniMax", "api_key": raw_key},
        )
        self.assertEqual(response.status_code, 200)

        record = get_user_provider_key(self.user.id, "minimax")
        self.assertIsNotNone(record)
        self.assertNotEqual(record.encrypted_key, raw_key)
        self.assertEqual(decrypt_key(record.encrypted_key), raw_key)

        with patch.dict(os.environ, {
            "MINIMAX_API_KEY": "sk-cp-server-fallback-key-9999",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            resolution = resolve_provider_credentials("minimax", user_id=self.user.id)

        self.assertEqual(resolution.key_source, "user_database")
        self.assertEqual(resolution.api_key, raw_key)
        self.assertEqual(resolution.key_suffix, "1234")
        self.assertEqual(resolution.provider_type, "minimax")
        self.assertEqual(resolution.base_url, "https://api.minimaxi.com/v1")
        self.assertEqual(resolution.model, "MiniMax-M2.7-test")

    def test_minimax_user_key_wins_over_env_and_factory_uses_raw_decrypted_key(self):
        raw_key = "sk-cp-minimax-user-priority-5678"
        self.client.post(
            "/api/api-keys",
            headers=self.headers,
            json={"provider": "minimax", "api_key": raw_key},
        )

        with patch.dict(os.environ, {
            "MINIMAX_API_KEY": "sk-cp-server-fallback-key-0000",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }), patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
            create_provider(ParticipantConfig(model="minimax"), user_id=self.user.id)

        kwargs = provider_class.call_args.kwargs
        self.assertEqual(kwargs["api_key"], raw_key)
        self.assertNotIn("fernet:", kwargs["api_key"])
        self.assertNotIn("****", kwargs["api_key"])
        self.assertEqual(kwargs["base_url"], "https://api.minimaxi.com/v1")
        self.assertEqual(kwargs["model"], "MiniMax-M2.7-test")

    def test_minimax_falls_back_to_env_when_user_key_missing(self):
        with patch.dict(os.environ, {
            "MINIMAX_API_KEY": "sk-cp-minimax-env-fallback-2468",
            "MINIMAX_MODEL": "MiniMax-M2.7-test",
        }):
            resolution = resolve_provider_credentials("minimax", user_id=999999)

        self.assertEqual(resolution.key_source, "server_fallback")
        self.assertEqual(resolution.api_key, "sk-cp-minimax-env-fallback-2468")
        self.assertEqual(resolution.key_suffix, "2468")
