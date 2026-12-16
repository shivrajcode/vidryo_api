-- -- =====================================================================
-- -- 0007 SECURITY. Access model:
-- --   * The HTML/JS frontend talks ONLY to FastAPI (plus Supabase Auth for login).
-- --   * FastAPI uses the server-side secret key, which bypasses RLS,
-- --     and enforces school_id + role on every query.
-- --   * RLS is enabled on every table with NO policies, so the public
-- --     (publishable/anon) key cannot read or write any table directly.
-- -- =====================================================================

-- do $$
-- declare t record;
-- begin
--   for t in
--     select tablename from pg_tables where schemaname = 'public'
--   loop
--     execute format('alter table public.%I enable row level security', t.tablename);
--     execute format('revoke all on public.%I from anon, authenticated', t.tablename);
--   end loop;
-- end $$;

-- revoke all on public.ai_usage_school_month, public.ai_usage_tool_month, public.test_results_summary
--   from anon, authenticated;

-- -- tables created later should also not be exposed by default
-- alter default privileges in schema public revoke all on tables from anon, authenticated;


-- =====================================================================
-- 0007 SECURITY + RLS
-- Vidyro: backend-only database access.
--
-- Frontend roles:
--   anon, authenticated: no direct application-table access.
--
-- Backend:
--   service_role: database access through FastAPI only.
--
-- IMPORTANT:
--   service_role bypasses RLS. FastAPI must enforce school_id,
--   user role, and read/write permissions on every request.
--   Operations AI assistant endpoints must remain read-only.
-- =====================================================================

-- 1. Enable RLS on every existing public table.
do $$
declare
    t record;
begin
    for t in
        select tablename
        from pg_tables
        where schemaname = 'public'
    loop
        execute format(
            'alter table public.%I enable row level security',
            t.tablename
        );
    end loop;
end $$;

-- 2. Remove existing direct grants from frontend roles
--    and remove unnecessary grants from service_role.
revoke all privileges on all tables in schema public
from public, anon, authenticated, service_role;

-- 3. Give the backend SELECT access to public tables and views.
grant select on all tables in schema public to service_role;

-- 4. Give the backend normal write permissions on BASE TABLES only.
--    No TRUNCATE, REFERENCES, or TRIGGER privileges are granted.
do $$
declare
    t record;
begin
    for t in
        select tablename
        from pg_tables
        where schemaname = 'public'
    loop
        execute format(
            'grant insert, update, delete on table public.%I to service_role',
            t.tablename
        );
    end loop;
end $$;

-- 5. Remove direct sequence privileges from frontend roles.
revoke all privileges on all sequences in schema public
from public, anon, authenticated, service_role;

-- 6. Grant sequence access to the backend where needed.
grant usage, select, update
on all sequences in schema public
to service_role;

-- 7. Set default table privileges for future objects created by postgres.
alter default privileges for role postgres in schema public
revoke all on tables from public, anon, authenticated, service_role;

alter default privileges for role postgres in schema public
grant select, insert, update, delete on tables to service_role;

-- 8. Set default sequence privileges for future objects created by postgres.
alter default privileges for role postgres in schema public
revoke all on sequences from public, anon, authenticated, service_role;

alter default privileges for role postgres in schema public
grant usage, select, update on sequences to service_role;

-- =====================================================================
-- END 0007
-- =====================================================================
