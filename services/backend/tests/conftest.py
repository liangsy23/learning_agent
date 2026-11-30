import os
import secrets
from uuid import uuid4

import httpx
import pytest
from learning.auth import hasher
from learning.db import User, sessions


@pytest.fixture
def accounts():
    names = ["test-" + uuid4().hex[:12] for _ in range(2)]
    password = secrets.token_urlsafe(20)
    with sessions.begin() as db:
        db.add_all(User(name=n, password_hash=hasher.hash(password)) for n in names)
    return names, password


@pytest.fixture
def client():
    with httpx.Client(
        base_url=os.getenv("TEST_BACKEND", "http://127.0.0.1:8010"),
        headers={"X-Learning-Client": "1"},
        trust_env=False,
    ) as client:
        yield client
