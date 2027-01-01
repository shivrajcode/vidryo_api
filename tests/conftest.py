import os

# Tests never touch the real Supabase project or AI provider.
os.environ.update(
    {
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_PUBLISHABLE_KEY": "sb_publishable_test",
        "SUPABASE_SECRET_KEY": "sb_secret_test",
        "APP_ENV": "test",
        "DEMO_PASSWORD": "",
        "AI_API_KEY": "",
        "AI_BASE_URL": "http://127.0.0.1:1/v1",
    }
)

import pytest  # noqa: E402


@pytest.fixture
def anyio_backend():
    return "asyncio"
