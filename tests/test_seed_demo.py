import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

from scripts.seed_demo import ensure_user


def _client():
    admin = AsyncMock()
    admin.create_user.return_value = SimpleNamespace(user=SimpleNamespace(id="new-id"))
    return SimpleNamespace(auth=SimpleNamespace(admin=admin)), admin


def test_existing_login_is_left_untouched():
    sb, admin = _client()
    assert asyncio.run(ensure_user(sb, "a@vidyro.test", "other-pw", {"a@vidyro.test": "old-id"})) == "old-id"
    assert admin.mock_calls == []


def test_missing_login_is_created_with_the_demo_password():
    sb, admin = _client()
    assert asyncio.run(ensure_user(sb, "a@vidyro.test", "pw", {})) == "new-id"
    admin.create_user.assert_awaited_once_with({"email": "a@vidyro.test", "password": "pw", "email_confirm": True})
