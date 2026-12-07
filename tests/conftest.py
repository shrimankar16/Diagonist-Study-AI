"""
Test setup. Environment variables are set BEFORE the backend is imported so
tests use a throw-away storage folder, the offline AI provider (no API key,
no network) and fast password hashing.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="study_ai_test_")
os.environ["AI_PROVIDER"] = "offline"
os.environ["GEMINI_API_KEY"] = ""
os.environ["PASSWORD_HASH_ITERATIONS"] = "1000"
os.environ["FRONTEND_DIST"] = str(ROOT / "does-not-exist")

import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:   # `with` runs the lifespan (creates tables + demo user)
        yield c


@pytest.fixture(scope="session")
def auth(client):
    r = client.post("/api/auth/login", json={"email": "student@demo.com", "password": "demo123"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}
