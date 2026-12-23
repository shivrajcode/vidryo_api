from uuid import uuid4

from app.core.auth import User, get_current_user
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

def test_super_admin_can_list_active_schools(monkeypatch):
    import app.routers.system as system

    school_rows = [
        {"id": str(uuid4()), "name": "Alpha School", "code": "ALPHA"},
        {"id": str(uuid4()), "name": "Beta School", "code": "BETA"},
    ]

    class MockQuery:
        def select(self, fields):
            assert fields == "id, name, code"
            return self

        def eq(self, field, value):
            assert field == "is_active"
            assert value is True
            return self

        def order(self, field):
            assert field == "name"
            return self

        async def execute(self):
            from types import SimpleNamespace
            return SimpleNamespace(data=school_rows)

    class MockSupabase:
        def table(self, name):
            assert name == "schools"
            return MockQuery()

    monkeypatch.setattr(system, "get_supabase", lambda: MockSupabase())

    admin = User(
        id=uuid4(),
        school_id=None,
        role="super_admin",
        full_name="Super Admin",
        preferred_language="en",
    )

    app.dependency_overrides[get_current_user] = lambda: admin
    try:
        with TestClient(app) as client:
            response = client.get("/api/schools")
        assert response.status_code == 200
        assert response.json() == school_rows
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_school_admin_cannot_list_all_schools():
    admin = User(
        id=uuid4(),
        school_id=uuid4(),
        role="school_admin",
        full_name="School Admin",
        preferred_language="en",
    )

    app.dependency_overrides[get_current_user] = lambda: admin
    try:
        with TestClient(app) as client:
            response = client.get("/api/schools")
        assert response.status_code == 403
        assert response.json()["detail"] == "Only Super Admin can list all schools"
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_schools_endpoint_requires_authentication():
    with TestClient(app) as client:
        response = client.get("/api/schools")
    assert response.status_code == 401

