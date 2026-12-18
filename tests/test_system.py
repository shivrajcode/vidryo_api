from fastapi.testclient import TestClient

from app.main import app


def test_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}


def test_config_never_exposes_secret():
    with TestClient(app) as client:
        body = client.get("/api/config").json()
        assert set(body) == {"supabase_url", "supabase_publishable_key"}
        assert "sb_secret" not in str(body)


def test_protected_routes_require_token():
    with TestClient(app) as client:
        assert client.get("/api/me").status_code == 401
        assert client.get("/api/ai/tools").status_code == 401
        assert client.post("/api/ai/run", json={"tool_key": "ai_playground", "prompt": "hi"}).status_code == 401


def test_garbage_token_rejected():
    with TestClient(app) as client:
        r = client.get("/api/me", headers={"Authorization": "Bearer not-a-jwt"})
        assert r.status_code == 401


def test_frontend_served():
    with TestClient(app) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "Vidyro" in r.text


def _settings(**overrides):
    from app.core.config import Settings
    return Settings(_env_file=None, **overrides)


def test_demo_accounts_only_in_local(monkeypatch):
    import app.routers.system as system

    monkeypatch.setattr(system, "get_settings", lambda: _settings(app_env="local", demo_password="pw-123456"))
    with TestClient(app) as client:
        body = client.get("/api/config").json()
        assert body["demo"]["password"] == "pw-123456"
        assert any(a["email"] == "teacher@vidyro.test" for a in body["demo"]["accounts"])

    monkeypatch.setattr(system, "get_settings", lambda: _settings(app_env="production", demo_password="pw-123456"))
    with TestClient(app) as client:
        assert "demo" not in client.get("/api/config").json()
