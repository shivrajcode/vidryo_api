"""One shared Supabase client for the whole app.

It uses the SECRET key, so it bypasses RLS. That is intended: every table
has RLS on with no policies, and FastAPI is the only thing allowed to touch
the database. It is therefore FastAPI's job to scope every query by the
caller's school_id and role (see app/core/auth.py).
"""

from supabase import AsyncClient, create_async_client

from app.core.config import get_settings

_client: AsyncClient | None = None


async def init_supabase() -> AsyncClient:
    global _client
    settings = get_settings()
    _client = await create_async_client(
        settings.supabase_url, settings.supabase_secret_key.get_secret_value()
    )
    return _client


def get_supabase() -> AsyncClient:
    if _client is None:
        raise RuntimeError("Supabase client not initialised; is the app lifespan running?")
    return _client
