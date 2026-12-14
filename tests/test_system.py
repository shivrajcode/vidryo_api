import os

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
os.environ.setdefault("SUPABASE_SECRET_KEY", "sb_secret_test")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_health():
    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"status": "ok"}


def test_config_never_exposes_secret():
    with TestClient(app) as client:
        body = client.get("/api/config").json()
        assert "supabase_publishable_key" in body
        assert "secret" not in str(body).lower().replace("supabase_publishable_key", "")


def test_protected_route_requires_token():
    with TestClient(app) as client:
        assert client.get("/api/me").status_code == 401
        assert client.get("/api/ai/").status_code == 401


def test_frontend_served():
    with TestClient(app) as client:
        r = client.get("/")
        assert r.status_code == 200
        assert "Vidyro" in r.text


def test_garbage_token_rejected():
    with TestClient(app) as client:
        r = client.get("/api/me", headers={"Authorization": "Bearer not-a-jwt"})
        assert r.status_code == 401
