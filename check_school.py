

import asyncio

from app.core.supabase import init_supabase


async def main():
    sb = await init_supabase()

    result = await (
        sb.table("schools")
        .select("id, name, code, is_active")
        .eq("id", "e4fb6c27-ca63-42c3-b099-b638b90c5bac")
        .eq("is_active", True)
        .limit(1)
        .execute()
    )

    print("Backend database result:", result.data)


asyncio.run(main())
