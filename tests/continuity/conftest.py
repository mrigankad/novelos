"""A fresh database per test (see tests/conftest.py), and a TestClient on the real app, for the continuity tests."""

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(isolated_database, monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LOCAL_ONLY", "0")
    monkeypatch.delenv("NOVEL_OS_PASSWORD", raising=False)
    from server import db
    db.reset_engine()
    from server.main import create_app
    with TestClient(create_app()) as c:
        yield c
    db.reset_engine()


@pytest.fixture
def project(client):
    return client.post("/api/projects", json={"title": "The Glass Orchard", "genre": "Literary"}).json()
