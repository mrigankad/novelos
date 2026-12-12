"""Connection base_url guard through the settings API: refused on save, never contacted when stored."""

from __future__ import annotations


def test_settings_api_refuses_plaintext_remote_endpoint(client):
    r = client.post("/api/settings/connections", json={"provider": "openai_compatible", "base_url": "http://203.0.113.4/v1",
                                              "api_key": "sk-test", "default_model": "m"})
    assert r.status_code == 422
    assert "https" in r.json()["detail"]


def test_settings_api_refuses_metadata_endpoint_on_update(client):
    created = client.post("/api/settings/connections", json={"provider": "openai_compatible",
                                                    "base_url": "https://api.example.com/v1",
                                                    "api_key": "sk-test", "default_model": "m"})
    assert created.status_code == 201
    cid = created.json()["id"]
    r = client.patch(f"/api/settings/connections/{cid}", json={"base_url": "http://169.254.169.254/"})
    assert r.status_code == 422


def test_models_listing_never_contacts_a_stored_bad_endpoint(client, monkeypatch):
    from core import model_catalog
    from server import db
    from server.models import Connection
    created = client.post("/api/settings/connections", json={"provider": "openai_compatible",
                                                    "base_url": "https://api.example.com/v1",
                                                    "api_key": "sk-test", "default_model": "m"})
    cid = created.json()["id"]
    # Simulate a row written before the rule existed.
    with db.session_scope() as s:
        row = s.get(Connection, cid)
        row.base_url = "http://169.254.169.254/latest"
        s.add(row)
    called = []
    monkeypatch.setattr(model_catalog, "_http_json", lambda *a, **k: called.append(a) or {"data": []})
    r = client.get(f"/api/settings/connections/{cid}/models")
    assert r.json()["ok"] is False
    assert called == []
