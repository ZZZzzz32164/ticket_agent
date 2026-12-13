import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_tmp = tempfile.mkdtemp(prefix="ticket_agent_test_")
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "test.db").replace("\\", "/")
os.environ["LLM_ENABLED"] = "0"
os.environ["JWT_SECRET"] = "test-secret"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import hash_password  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def staff(client):
    db = SessionLocal()
    for username, name, role in [("agent1", "客服甲", "agent"), ("boss", "主管乙", "supervisor")]:
        if not db.query(User).filter(User.username == username).first():
            db.add(User(username=username, name=name, role=role, password_hash=hash_password("123456")))
    db.commit()
    db.close()
    tokens = {}
    for username in ("agent1", "boss"):
        r = client.post("/api/auth/login", json={"username": username, "password": "123456"})
        assert r.status_code == 200, r.text
        tokens[username] = {"Authorization": "Bearer " + r.json()["token"]}
    return tokens


@pytest.fixture(scope="session")
def customer(client):
    r = client.post("/api/auth/register", json={"username": "cust1", "password": "123456", "name": "客户甲"})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {"Authorization": "Bearer " + token}
