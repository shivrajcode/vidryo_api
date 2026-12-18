-- =====================================================================
-- 0007 SECURITY. Access model:
--   * The HTML/JS frontend talks ONLY to FastAPI (plus Supabase Auth for login).
--   * FastAPI uses the server-side secret key, which bypasses RLS,
--     and enforces school_id + role on every query.
--   * RLS is enabled on every table with NO policies, so the public
--     (publishable/anon) key cannot read or write any table directly.
-- =====================================================================

do $$
declare t record;
begin
  for t in
    select tablename from pg_tables where schemaname = 'public'
  loop
    execute format('alter table public.%I enable row level security', t.tablename);
    execute format('revoke all on public.%I from anon, authenticated', t.tablename);
  end loop;
end $$;

revoke all on public.ai_usage_school_month, public.ai_usage_tool_month, public.test_results_summary
  from anon, authenticated;

-- tables created later should also not be exposed by default
alter default privileges in schema public revoke all on tables from anon, authenticated;
