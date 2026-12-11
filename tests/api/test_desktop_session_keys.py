"""Desktop memory-only keys: held in process memory, never written to the connection table."""

import pytest
from sqlmodel import Session, select

from server import keystore
from server import db
from server.models import Connection

SECRET = "sk-desktop-SECRETVALUE-7c1d"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("OLLAMA_API_KEY", "NOVEL_OS_LLM_PROVIDER", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    from server.routers import settings as st
    monkeypatch.setattr(st, "_probe_local_ollama", lambda base: False)
    monkeypatch.setattr(st, "_has_claude_cli", lambda: False)
    keystore.store.clear()
    yield
    keystore.store.clear()


@pytest.fixture
def desktop(monkeypatch):
    monkeypatch.setenv(keystore.DESKTOP_ENV, "1")


def _db_keys(provider: str) -> list[str]:
    with Session(db.engine()) as s:
        return [c.api_key for c in s.exec(select(Connection).where(Connection.provider == provider)).all()]


# ---------------------------------------------------------------- the store itself

def test_store_set_get_delete_and_replace():
    store = keystore.MemoryKeyStore()
    store.set(" openai ", " sk-1 ")
    assert store.get("openai") == "sk-1" and store.has("openai")
    assert store.providers() == ["openai"]
    store.replace({"groq": "gsk-2", "anthropic": "", "  ": "x"})
    assert store.providers() == ["groq"] and not store.has("openai")
    assert store.delete("groq") is True and store.delete("groq") is False
    with pytest.raises(ValueError):
        store.set("", "k")
    with pytest.raises(ValueError):
        store.set("openai", "   ")
    with pytest.raises(ValueError):
        store.set("openai", "k" * (keystore.MAX_KEY_CHARS + 1))


def test_resolve_prefers_memory_then_stored(monkeypatch):
    monkeypatch.setattr(keystore, "store", keystore.MemoryKeyStore())
    assert keystore.resolve_key("openai", "db-key") == "db-key"
    keystore.store.set("openai", "mem-key")
    assert keystore.resolve_key("openai", "db-key") == "mem-key"
    assert keystore.resolve_key("openai", "") == "mem-key"


def test_desktop_mode_flag(monkeypatch):
    monkeypatch.delenv(keystore.DESKTOP_ENV, raising=False)
    assert keystore.desktop_mode() is False
    monkeypatch.setenv(keystore.DESKTOP_ENV, "1")
    assert keystore.desktop_mode() is True


# ---------------------------------------------------------------- over the API

def test_session_keys_endpoints_are_desktop_only(client, monkeypatch):
    monkeypatch.delenv(keystore.DESKTOP_ENV, raising=False)
    assert client.put("/api/settings/desktop/session-keys", json={"keys": {"openai": SECRET}}).status_code == 404
    assert client.get("/api/settings/desktop/session-keys").status_code == 404


def test_desktop_keys_go_to_memory_not_the_database(client, desktop):
    r = client.put("/api/settings/desktop/session-keys", json={"keys": {"openai": SECRET}})
    assert r.status_code == 200 and r.json() == {"providers": ["openai"]}
    assert SECRET not in client.get("/api/settings/desktop/session-keys").text

    r = client.post("/api/settings/connections", json={"provider": "openai", "api_key": SECRET,
                                                       "default_model": "gpt-4o"})
    assert r.status_code == 201
    assert SECRET not in r.text
    assert r.json()["has_key"] is True and r.json()["key_last4"] == SECRET[-4:]
    assert _db_keys("openai") == [""]  # the row exists, the key never reached the table

    from server import llm
    with Session(db.engine()) as s:
        conn = s.exec(select(Connection).where(Connection.provider == "openai")).one()
        assert llm.route_for_connection(conn).api_key == SECRET


def test_desktop_update_and_delete_keep_db_clean(client, desktop):
    c = client.post("/api/settings/connections", json={"provider": "groq"}).json()
    assert c["has_key"] is False
    r = client.patch(f"/api/settings/connections/{c['id']}", json={"api_key": SECRET})
    assert r.json()["has_key"] is True
    assert _db_keys("groq") == [""]
    assert client.delete(f"/api/settings/connections/{c['id']}").status_code == 204
    assert not keystore.store.has("groq")


def test_web_mode_still_stores_the_key_in_the_database(client, monkeypatch):
    monkeypatch.delenv(keystore.DESKTOP_ENV, raising=False)
    r = client.post("/api/settings/connections", json={"provider": "openai", "api_key": SECRET})
    assert r.json()["has_key"] is True
    assert _db_keys("openai") == [SECRET]
    assert not keystore.store.has("openai")


def test_replacing_session_keys_drops_removed_providers(client, desktop):
    client.put("/api/settings/desktop/session-keys", json={"keys": {"openai": SECRET, "groq": "gsk-x"}})
    client.put("/api/settings/desktop/session-keys", json={"keys": {"groq": "gsk-y"}})
    assert keystore.store.providers() == ["groq"] and keystore.store.get("groq") == "gsk-y"
    r = client.put("/api/settings/desktop/session-keys", json={"keys": {"openai": "  "}})
    assert r.json() == {"providers": []}


def test_reachability_reports_unreachable_only_after_failed_tests(client, monkeypatch):
    from server.routers import settings as st
    assert client.get("/api/settings/reachability").json() == {"state": "unknown", "failing": []}
    c = client.post("/api/settings/connections", json={"provider": "openai", "api_key": "sk-test-1234567"}).json()

    class Down:
        def complete(self, **_kw):
            raise ConnectionError("connection refused")

    monkeypatch.setattr(st.llm, "client_for", lambda route, max_tokens=40: Down())
    r = client.post(f"/api/settings/connections/{c['id']}/test").json()
    assert r["ok"] is False
    assert client.get("/api/settings/reachability").json() == {"state": "unreachable", "failing": ["openai"]}

    class Up:
        model = "m"

        def complete(self, **_kw):
            return "Hello there."

    monkeypatch.setattr(st.llm, "client_for", lambda route, max_tokens=40: Up())
    client.post(f"/api/settings/connections/{c['id']}/test")
    assert client.get("/api/settings/reachability").json()["state"] == "ok"
    st._last_test.clear()
