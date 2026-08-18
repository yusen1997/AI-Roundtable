import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.database.custom_models import get_custom_model
from app.database.users import get_user_by_username
from app.models.chat import ChatMessage, ParticipantConfig
from app.orchestrator.chatroom import ChatRoomOrchestrator
from app.providers.factory import create_provider
from app.security.encryption import decrypt_key
from main import app


class CustomModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.previous_database_path = os.environ.get("AI_ROUNDTABLE_DB_PATH")
        cls.previous_secret = os.environ.get("API_KEY_ENCRYPTION_SECRET")
        cls.previous_allow_private = os.environ.get("ALLOW_PRIVATE_CUSTOM_MODEL_URLS")
        os.environ["AI_ROUNDTABLE_DB_PATH"] = str(
            Path(cls.temp_directory.name) / "custom-models-test.db"
        )
        os.environ["API_KEY_ENCRYPTION_SECRET"] = "test-only-encryption-secret"
        os.environ.pop("ALLOW_PRIVATE_CUSTOM_MODEL_URLS", None)
        cls.client = TestClient(app)
        cls.user_a_headers = cls._register_and_login("custom_a")
        cls.user_b_headers = cls._register_and_login("custom_b")
        cls.user_a = get_user_by_username("custom_a")
        cls.user_b = get_user_by_username("custom_b")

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
        if cls.previous_allow_private is None:
            os.environ.pop("ALLOW_PRIVATE_CUSTOM_MODEL_URLS", None)
        else:
            os.environ["ALLOW_PRIVATE_CUSTOM_MODEL_URLS"] = cls.previous_allow_private
        cls.temp_directory.cleanup()

    @classmethod
    def _register_and_login(cls, username):
        cls.client.post("/api/auth/register", json={"username": username, "password": "123456"})
        login = cls.client.post("/api/auth/login", json={"username": username, "password": "123456"})
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    def payload(self, **overrides):
        data = {
            "display_name": "My Llama",
            "base_url": "https://example.com/v1",
            "model_id": "llama-3.1-70b",
            "api_key": "sk-custom-secret-9f2a",
            "description": "Private test model",
            "supports_streaming": True,
            "temperature_mode": "configurable",
            "temperature_value": 0.7,
            "token_parameter": "max_tokens",
            "supports_system_prompt": True,
        }
        data.update(overrides)
        return data

    def create_model(self, headers=None, **overrides):
        response = self.client.post(
            "/api/custom-models",
            headers=headers or self.user_a_headers,
            json=self.payload(**overrides),
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_create_model_encrypts_key_and_get_never_exposes_plain_key(self):
        created = self.create_model(display_name="Encrypted Model")
        record = get_custom_model(self.user_a.id, created["id"])

        self.assertIsNotNone(record)
        self.assertNotEqual(record.encrypted_api_key, "sk-custom-secret-9f2a")
        self.assertEqual(decrypt_key(record.encrypted_api_key), "sk-custom-secret-9f2a")

        listed = self.client.get("/api/custom-models", headers=self.user_a_headers)
        self.assertEqual(listed.status_code, 200)
        self.assertNotIn("sk-custom-secret-9f2a", listed.text)
        self.assertTrue(listed.json()[0]["has_api_key"])
        self.assertIn("****", listed.json()[0]["masked_key"])

    def test_user_isolation_for_read_edit_delete_and_factory(self):
        created = self.create_model(display_name="Private A")
        model_id = created["id"]

        self.assertEqual(
            self.client.get(f"/api/custom-models/{model_id}", headers=self.user_b_headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(
                f"/api/custom-models/{model_id}",
                headers=self.user_b_headers,
                json={"display_name": "Stolen"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/api/custom-models/{model_id}", headers=self.user_b_headers).status_code,
            404,
        )
        with self.assertRaises(ValueError):
            create_provider(ParticipantConfig(model=f"custom:{model_id}"), user_id=self.user_b.id)

    def test_provider_factory_resolves_custom_model_with_decrypted_key_and_capabilities(self):
        created = self.create_model(
            display_name="Factory Model",
            token_parameter="max_completion_tokens",
            temperature_mode="fixed",
            temperature_value=1.0,
            supports_streaming=False,
        )

        with patch("app.providers.factory.OpenAICompatibleProvider") as provider_class:
            create_provider(ParticipantConfig(model=f"custom:{created['id']}"), user_id=self.user_a.id)

        kwargs = provider_class.call_args.kwargs
        self.assertEqual(kwargs["name"], "Factory Model")
        self.assertEqual(kwargs["api_key"], "sk-custom-secret-9f2a")
        self.assertEqual(kwargs["base_url"], "https://example.com/v1")
        self.assertEqual(kwargs["model"], "llama-3.1-70b")
        self.assertFalse(kwargs["supports_streaming"])
        self.assertEqual(kwargs["capabilities"]["token_parameter"], "max_completion_tokens")
        self.assertEqual(kwargs["capabilities"]["temperature"]["mode"], "fixed")

    def test_models_api_merges_user_custom_models_without_affecting_public_system_models(self):
        created = self.create_model(display_name="Visible In Library")
        public_models = self.client.get("/api/models").json()
        self.assertFalse(any(model["id"] == f"custom:{created['id']}" for model in public_models))

        private_models = self.client.get("/api/models", headers=self.user_a_headers).json()
        custom = next(model for model in private_models if model["id"] == f"custom:{created['id']}")
        self.assertEqual(custom["name"], "Visible In Library")
        self.assertTrue(custom["is_custom"])
        self.assertEqual(custom["provider"], "custom")
        self.assertTrue(any(model["id"] == "deepseek" for model in private_models))

    def test_invalid_and_private_urls_are_rejected_by_default(self):
        cases = [
            "file:///tmp/model",
            "http://localhost:8000/v1",
            "http://127.0.0.1:8000/v1",
            "http://169.254.169.254/latest",
            "http://192.168.1.10/v1",
        ]
        for index, base_url in enumerate(cases):
            response = self.client.post(
                "/api/custom-models",
                headers=self.user_a_headers,
                json=self.payload(display_name=f"Bad URL {index}", base_url=base_url),
            )
            self.assertEqual(response.status_code, 422, base_url)

    def test_private_url_development_override(self):
        with patch.dict(os.environ, {"ALLOW_PRIVATE_CUSTOM_MODEL_URLS": "true"}):
            created = self.create_model(
                display_name="Local Dev",
                base_url="http://127.0.0.1:8000/v1",
                no_api_key_required=True,
                api_key=None,
            )
        self.assertFalse(created["has_api_key"])

    def test_test_connection_success_and_auth_failure_are_safe(self):
        success_reply = ChatMessage(role="assistant", speaker="Custom", content="OK")
        with patch(
            "app.providers.openai_compatible.OpenAICompatibleProvider.generate",
            new=AsyncMock(return_value=success_reply),
        ):
            response = self.client.post(
                "/api/custom-models/test",
                headers=self.user_a_headers,
                json=self.payload(display_name="Test Success"),
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])

        with patch(
            "app.providers.openai_compatible.OpenAICompatibleProvider.generate",
            new=AsyncMock(side_effect=RuntimeError("401 invalid api key sk-custom-secret-9f2a")),
        ):
            response = self.client.post(
                "/api/custom-models/test",
                headers=self.user_a_headers,
                json=self.payload(display_name="Test Failure"),
            )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["success"])
        self.assertNotIn("sk-custom-secret-9f2a", response.text)

    def test_edit_without_key_keeps_current_key_and_with_new_key_replaces_it(self):
        created = self.create_model(display_name="Editable")
        model_id = created["id"]
        original = get_custom_model(self.user_a.id, model_id).encrypted_api_key

        response = self.client.patch(
            f"/api/custom-models/{model_id}",
            headers=self.user_a_headers,
            json={"display_name": "Editable Renamed"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_custom_model(self.user_a.id, model_id).encrypted_api_key, original)

        response = self.client.patch(
            f"/api/custom-models/{model_id}",
            headers=self.user_a_headers,
            json={"api_key": "sk-new-custom-key-1234"},
        )
        self.assertEqual(response.status_code, 200)
        updated = get_custom_model(self.user_a.id, model_id)
        self.assertNotEqual(updated.encrypted_api_key, original)
        self.assertEqual(decrypt_key(updated.encrypted_api_key), "sk-new-custom-key-1234")

    def test_delete_model(self):
        created = self.create_model(display_name="Delete Me")
        response = self.client.delete(
            f"/api/custom-models/{created['id']}",
            headers=self.user_a_headers,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(get_custom_model(self.user_a.id, created["id"]))

    def test_chatroom_and_werewolf_accept_custom_model_ids(self):
        created = self.create_model(display_name="Accepted Everywhere")
        custom_id = f"custom:{created['id']}"
        room = self.client.post(
            "/api/chatroom/create",
            json={"participants": [{"model": custom_id}]},
        )
        self.assertEqual(room.status_code, 200)

        werewolf = self.client.post(
            "/api/werewolf/create",
            headers=self.user_a_headers,
            json={
                "player_count": 3,
                "config": {"roles": {"werewolf": 1, "villager": 2}},
                "players": [{"model": custom_id}, {"model": "deepseek"}, {"model": "kimi"}],
            },
        )
        self.assertEqual(werewolf.status_code, 200)
        self.assertEqual(werewolf.json()["seats"][0]["ai_model"], custom_id)

    def test_chatroom_dynamic_mention_alias_for_custom_model(self):
        participant = ParticipantConfig(model="custom:42")
        orchestrator = ChatRoomOrchestrator(
            session=type("Session", (), {"id": "s", "participants": []})(),
            participants=[participant],
        )
        self.assertEqual(orchestrator._participant_mentions()["custom42"], "custom:42")
