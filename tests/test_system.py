from fastapi.testclient import TestClient

from app.main import app


def test_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}


def test_config_never_exposes_secret():
    with TestClient(app) as client:
        response = client.get("/api/config")
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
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

    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(system, "get_settings", lambda: _settings(app_env="local", demo_password="pw-123456"))
    with TestClient(app) as client:
        body = client.get("/api/config").json()
        assert body["demo"]["password"] == "pw-123456"
        assert any(a["email"] == "teacher@vidyro.test" for a in body["demo"]["accounts"])

    monkeypatch.setattr(system, "get_settings", lambda: _settings(app_env="production", demo_password="pw-123456"))
    with TestClient(app) as client:
        assert "demo" not in client.get("/api/config").json()


def test_demo_password_is_never_public_on_vercel(monkeypatch):
    """Even when the local .env, with APP_ENV=local, was copied to Vercel."""
    from app.routers import system

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(system, "get_settings", lambda: _settings(app_env="local", demo_password="pw-123456"))
    with TestClient(app) as client:
        response = client.get("/api/config")
        assert "demo" not in response.json()
        assert "pw-123456" not in response.text


def test_demo_requires_explicit_local_environment_and_password(monkeypatch):
    from app.routers import system

    monkeypatch.delenv("APP_ENV", raising=False)
    for settings in (
        _settings(demo_password="fixture"),
        _settings(app_env="local", demo_password=None),
        _settings(app_env="local", demo_password=""),
        _settings(app_env="local", demo_password="   "),
    ):
        monkeypatch.setattr(system, "get_settings", lambda: settings)
        with TestClient(app) as client:
            assert "demo" not in client.get("/api/config").json()


def test_unknown_api_path_is_json_404():
    with TestClient(app) as client:
        r = client.get("/api/does-not-exist")
        assert r.status_code == 404
        assert r.json() == {"detail": "Not Found"}


def test_client_routes_get_the_react_page():
    # Deep links like /app/cost-meter must load the app (or the "not built" page), not 404.
    with TestClient(app) as client:
        for path in ("/app", "/app/cost-meter", "/login", "/dashboard.html"):
            r = client.get(path)
            assert r.status_code == 200, path
            assert "Vidyro" in r.text


def test_spa_fallback_cannot_read_files_outside_dist():
    with TestClient(app) as client:
        for path in ("/..%2F..%2F.env", "/%2e%2e/%2e%2e/.env", "/../app/main.py"):
            r = client.get(path)
            assert "SUPABASE" not in r.text and "create_app" not in r.text, path


def test_school_search_is_public_small_and_safe(monkeypatch):
    from types import SimpleNamespace
    from app.routers import system

    asked = []

    class Query:
        def select(self, columns): asked.append(columns); return self
        def eq(self, *args): asked.append(args); return self
        def or_(self, text): asked.append(text); return self
        def order(self, _): return self
        def limit(self, n): asked.append(n); return self
        async def execute(self):
            return SimpleNamespace(data=[{"id": "1", "name": "Shree Demo", "code": "D", "address": None}])

    monkeypatch.setattr(system, "get_supabase", lambda: SimpleNamespace(table=lambda _: Query()))
    client = TestClient(app)
    assert client.get("/api/schools").status_code == 422  # no way to ask for every school
    assert client.get("/api/schools?q=a").status_code == 422
    assert client.get("/api/schools", params={"q": "%%"}).json() == []
    assert not asked
    body = client.get("/api/schools", params={"q": 'Shree%",is_active.eq.false,"'}).json()
    assert body == [{"id": "1", "name": "Shree Demo", "code": "D", "address": None}]
    assert asked == ["id, name, code, address", ("is_active", True),
                     'name.ilike."%Shree ,is active.eq.false,%",code.ilike."%Shree ,is active.eq.false,%"', 8]
