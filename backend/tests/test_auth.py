import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app.database.users import get_user_by_username
from main import app


class AuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_directory = tempfile.TemporaryDirectory()
        cls.previous_database_path = os.environ.get("AI_ROUNDTABLE_DB_PATH")
        os.environ["AI_ROUNDTABLE_DB_PATH"] = str(
            Path(cls.temp_directory.name) / "auth-test.db"
        )
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        if cls.previous_database_path is None:
            os.environ.pop("AI_ROUNDTABLE_DB_PATH", None)
        else:
            os.environ["AI_ROUNDTABLE_DB_PATH"] = cls.previous_database_path
        cls.temp_directory.cleanup()

    def test_register_login_and_get_current_user(self):
        register_response = self.client.post(
            "/api/auth/register",
            json={"username": "testuser", "password": "123456"},
        )
        self.assertEqual(register_response.status_code, 201)
        self.assertEqual(
            register_response.json(), {"message": "registered successfully"}
        )

        stored_user = get_user_by_username("testuser")
        self.assertIsNotNone(stored_user)
        self.assertNotEqual(stored_user.password_hash, "123456")
        self.assertTrue(stored_user.password_hash.startswith(("$2a$", "$2b$")))

        login_response = self.client.post(
            "/api/auth/login",
            json={"username": "testuser", "password": "123456"},
        )
        self.assertEqual(login_response.status_code, 200)
        token = login_response.json()["access_token"]
        self.assertEqual(login_response.json()["token_type"], "bearer")

        me_response = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(me_response.status_code, 200)
        self.assertEqual(me_response.json()["username"], "testuser")
        self.assertNotIn("password_hash", me_response.json())

    def test_wrong_password_and_missing_token_are_rejected(self):
        self.client.post(
            "/api/auth/register",
            json={"username": "wrongpass", "password": "correct-password"},
        )
        wrong_password = self.client.post(
            "/api/auth/login",
            json={"username": "wrongpass", "password": "incorrect-password"},
        )
        self.assertEqual(wrong_password.status_code, 401)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_duplicate_username_is_rejected(self):
        payload = {"username": "duplicate", "password": "123456"}
        self.assertEqual(self.client.post("/api/auth/register", json=payload).status_code, 201)
        response = self.client.post("/api/auth/register", json=payload)
        self.assertEqual(response.status_code, 409)
        self.assertIn("already registered", response.json()["detail"])
