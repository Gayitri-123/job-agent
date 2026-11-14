import os
import sys
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="jobagent-test-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/test.db")
os.environ.update(STORAGE_DIR=f"{_TMP}/storage", RUN_WORKER="false",
                  OPENAI_API_KEY="", SECRET_KEY="test-secret-0123456789abcdef0123456789abcdef")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.seed import seed  # noqa: E402

PASSWORDS = {"admin@jobagent.demo": "Admin123!", "manager@jobagent.demo": "Manager123!",
             "aisha@jobagent.demo": "Exec123!", "tom@jobagent.demo": "Exec123!",
             "oliver.bennett@example.com": "Candidate123!"}


@pytest.fixture(scope="session")
def client():
    seed()
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def tmpdir_root():
    return Path(_TMP)


@pytest.fixture(scope="session")
def login(client):
    cache = {}

    def _login(email: str) -> dict:
        if email not in cache:
            r = client.post("/api/auth/login", json={"email": email, "password": PASSWORDS[email]})
            assert r.status_code == 200, r.text
            cache[email] = {"Authorization": f"Bearer {r.json()['token']}", "_user": r.json()["user"]}
        return {"Authorization": cache[email]["Authorization"]}

    return _login
