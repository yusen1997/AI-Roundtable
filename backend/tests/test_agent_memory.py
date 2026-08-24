import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.database.users import create_user
from app.auth.password import hash_password
from app.memory.memory_models import AgentMemoryCreate
from app.memory.memory_service import (
    inject_memories_into_system_prompt,
    save_agent_memory,
)
from app.models.chat import ParticipantConfig
from app.providers.factory import create_provider
from main import app


class AgentMemoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.previous_database_path = os.environ.get("AI_ROUNDTABLE_DB_PATH")
        cls.previous_deepseek_key = os.environ.get("DEEPSEEK_API_KEY")
        os.environ["AI_ROUNDTABLE_DB_PATH"] = str(
            Path(cls.temp_directory.name) / "memory-test.db"
        )
        os.environ["DEEPSEEK_API_KEY"] = "sk-test-deepseek-memory"
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        if cls.previous_database_path is None:
            os.environ.pop("AI_ROUNDTABLE_DB_PATH", None)
        else:
            os.environ["AI_ROUNDTABLE_DB_PATH"] = cls.previous_database_path

        if cls.previous_deepseek_key is None:
            os.environ.pop("DEEPSEEK_API_KEY", None)
        else:
            os.environ["DEEPSEEK_API_KEY"] = cls.previous_deepseek_key
        cls.temp_directory.cleanup()

    def auth_headers(self, username: str) -> dict[str, str]:
        password = "123456"
        self.client.post(
            "/api/auth/register",
            json={"username": username, "password": password},
        )
        response = self.client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
        )
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def test_memory_crud_api(self):
        headers = self.auth_headers("memory-crud")

        create_response = self.client.post(
            "/api/memory",
            headers=headers,
            json={
                "agent_name": "DeepSeek",
                "memory_type": "preference",
                "content": "Prefer concise risk lists.",
            },
        )
        self.assertEqual(create_response.status_code, 201)
        memory = create_response.json()
        self.assertEqual(memory["agent_name"], "DeepSeek")
        self.assertNotIn("password", memory)

        list_response = self.client.get("/api/memory/DeepSeek", headers=headers)
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()), 1)
        self.assertEqual(list_response.json()[0]["content"], "Prefer concise risk lists.")

        delete_response = self.client.delete(f"/api/memory/{memory['id']}", headers=headers)
        self.assertEqual(delete_response.status_code, 200)
        self.assertEqual(delete_response.json()["message"], "memory deleted")

        empty_response = self.client.get("/api/memory/DeepSeek", headers=headers)
        self.assertEqual(empty_response.status_code, 200)
        self.assertEqual(empty_response.json(), [])

    def test_agent_specific_memory_includes_global_memory(self):
        headers = self.auth_headers("memory-global")
        self.client.post(
            "/api/memory",
            headers=headers,
            json={
                "agent_name": "global",
                "memory_type": "project",
                "content": "The project favors bilingual UI copy.",
            },
        )
        self.client.post(
            "/api/memory",
            headers=headers,
            json={
                "agent_name": "Kimi",
                "memory_type": "instruction",
                "content": "Challenge repeated assumptions.",
            },
        )

        kimi_response = self.client.get("/api/memory/Kimi", headers=headers)
        self.assertEqual(kimi_response.status_code, 200)
        contents = {item["content"] for item in kimi_response.json()}
        self.assertIn("The project favors bilingual UI copy.", contents)
        self.assertIn("Challenge repeated assumptions.", contents)

    def test_memory_injection_service(self):
        user = create_user(
            username="memory-service",
            password_hash=hash_password("123456"),
        )
        save_agent_memory(
            user.id,
            AgentMemoryCreate(
                agent_name="DeepSeek",
                memory_type="fact",
                content="User prefers deployment steps in Chinese.",
            ),
        )

        prompt = inject_memories_into_system_prompt(
            "Base prompt.",
            user_id=user.id,
            agent_name="DeepSeek",
        )
        self.assertIn("Relevant memories:", prompt)
        self.assertIn("User prefers deployment steps in Chinese.", prompt)

    def test_provider_factory_injects_memory_prompt(self):
        user = create_user(
            username="memory-provider",
            password_hash=hash_password("123456"),
        )
        save_agent_memory(
            user.id,
            AgentMemoryCreate(
                agent_name="DeepSeek",
                memory_type="instruction",
                content="Mention production risk before feature ideas.",
            ),
        )

        provider = create_provider(
            ParticipantConfig(model="deepseek", persona_type="analyst"),
            user_id=user.id,
        )
        self.assertIn("Relevant memories:", provider.system_prompt)
        self.assertIn("Mention production risk before feature ideas.", provider.system_prompt)


if __name__ == "__main__":
    unittest.main()
