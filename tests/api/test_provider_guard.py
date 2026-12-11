"""The fake provider and unknown ids are refused by the routes that save or run a model route."""

from server import providers_guard


def test_the_guard_refuses_fake_unless_NOVEL_OS_LLM_is_fake(monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    assert providers_guard.provider_error("fake") == "Unknown provider 'fake'"
    monkeypatch.setenv("NOVEL_OS_LLM", "fake")
    assert providers_guard.provider_error("fake") is None


def test_the_guard_accepts_catalogue_and_cli_ids_and_empty_default(monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    assert providers_guard.provider_error("") is None
    assert providers_guard.provider_error("openai") is None
    assert providers_guard.provider_error("codex_cli") is None
    assert providers_guard.provider_error("not_a_provider") == "Unknown provider 'not_a_provider'"


def test_roles_put_refuses_fake_in_production(client, project, monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    r = client.put("/api/settings/roles", json=[{"role": "scribe", "provider": "fake", "model": ""}])
    assert r.status_code == 422
    ok = client.put("/api/settings/roles", json=[{"role": "scribe", "provider": "openai", "model": ""}])
    assert ok.status_code == 200


def test_roles_put_allows_fake_when_forced(client, monkeypatch):
    monkeypatch.setenv("NOVEL_OS_LLM", "fake")
    r = client.put("/api/settings/roles", json=[{"role": "scribe", "provider": "fake", "model": ""}])
    assert r.status_code == 200


def test_playground_refuses_fake_and_unknown_ids(client, monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    assert client.post("/api/settings/playground", json={"provider": "fake", "prompt": "hi"}).status_code == 422
    assert client.post("/api/settings/playground", json={"provider": "nope", "prompt": "hi"}).status_code == 422


def test_agent_create_and_patch_refuse_fake(client, project, monkeypatch):
    monkeypatch.delenv("NOVEL_OS_LLM", raising=False)
    pid = project["id"]
    r = client.post(f"/api/projects/{pid}/agents", json={"name": "Ghost", "provider": "fake"})
    assert r.status_code == 422
    agent = client.post(f"/api/projects/{pid}/agents", json={"name": "Ghost", "provider": "openai"})
    assert agent.status_code == 201
    aid = agent.json()["id"]
    assert client.patch(f"/api/projects/{pid}/agents/{aid}", json={"provider": "fake"}).status_code == 422
    assert client.patch(f"/api/projects/{pid}/agents/{aid}", json={"provider": "gemini"}).status_code == 200
