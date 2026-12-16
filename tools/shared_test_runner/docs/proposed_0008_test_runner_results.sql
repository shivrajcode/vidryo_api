-- =====================================================================
-- PROPOSED - NOT APPLIED - NEEDS TEAM-LEAD APPROVAL
--
-- Draft of: supabase/migrations/20261214000008_test_runner_results.sql
-- Owner:    monitoring module (Raj Krishna)
--
-- It lives in tools/shared_test_runner/docs/ on purpose so that
-- `supabase db push` cannot pick it up. After approval, copy it into
-- supabase/migrations/ with the next free version number.
--
-- Why new tables instead of changing test_runs (see DATABASE_INTEGRATION.md):
--   * test_runs.passed is boolean, so BLOCKED cannot be stored there
--     without being forced into PASS or FAIL.
--   * test_cases / test_runs have no school_id, so school isolation cannot
--     be enforced on them.
--   * test_cases / test_runs are shared by every intern. Leaving them
--     untouched keeps all existing data and the test_results_summary
--     view working exactly as before.
--
-- Access model is the same as 0007: RLS on, no policies, no grants for
-- anon/authenticated. Only FastAPI (secret key) reads or writes, and it
-- takes school_id from CurrentUser, never from the request body.
-- =====================================================================

create table public.test_runner_runs (
  id                 uuid primary key default gen_random_uuid(),
  run_id             text not null unique
                     check (run_id ~ '^RUN-[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$'),
  school_id          uuid not null references public.schools (id) on delete cascade,
  module             text not null
                     check (module in ('ai_layer','assistant','operations','finance_hr','monitoring')),
  environment        text not null check (environment in ('local','staging')),  -- never production
  run_by             text not null,
  uploaded_by        uuid references public.profiles (id) on delete set null,
  started_at         timestamptz not null,
  completed_at       timestamptz not null,
  total_duration_ms  numeric(12,2) not null check (total_duration_ms >= 0),
  total_tests        integer not null check (total_tests >= 0),
  passed_tests       integer not null check (passed_tests >= 0),
  failed_tests       integer not null check (failed_tests >= 0),
  blocked_tests      integer not null check (blocked_tests >= 0),
  staging_approval   text,                    -- reference to the written approval
  runner_version     text,
  created_at         timestamptz not null default now(),
  check (passed_tests + failed_tests + blocked_tests = total_tests),
  check (environment = 'local' or staging_approval is not null),
  unique (id, school_id)                      -- lets results prove they share the run's school
);
create index test_runner_runs_school_idx
  on public.test_runner_runs (school_id, started_at desc);
create index test_runner_runs_module_idx
  on public.test_runner_runs (school_id, module, started_at desc);

create table public.test_runner_results (
  id                uuid primary key default gen_random_uuid(),
  run_uuid          uuid not null,
  school_id         uuid not null,
  test_case_ref     text not null,            -- id from the JSON suite, e.g. 'MON-001'
  test_case_name    text not null,
  owner             text not null,
  started_at        timestamptz not null,
  completed_at      timestamptz not null,
  duration_ms       numeric(12,2) not null check (duration_ms >= 0),
  response_time_ms  numeric(12,2) check (response_time_ms >= 0),
  http_status       integer check (http_status between 100 and 599),
  status            text not null check (status in ('PASS','FAIL','BLOCKED')),
  expected_result   text not null,
  actual_result     text,
  error_details     text,
  unique (run_uuid, test_case_ref),
  foreign key (run_uuid, school_id)
    references public.test_runner_runs (id, school_id) on delete cascade
);
create index test_runner_results_run_idx on public.test_runner_results (run_uuid);
create index test_runner_results_status_idx on public.test_runner_results (school_id, status);

-- Same lock-down as 0007 (that migration only covered tables that existed then).
alter table public.test_runner_runs    enable row level security;
alter table public.test_runner_results enable row level security;
revoke all on public.test_runner_runs, public.test_runner_results from anon, authenticated;

-- Per-run totals, computed in the database from the stored results.
create view public.test_runner_run_summary
with (security_invoker = true) as
select
  r.school_id,
  r.run_id,
  r.module,
  r.run_by,
  r.started_at,
  count(*)                                        as total,
  count(*) filter (where x.status = 'PASS')       as passed,
  count(*) filter (where x.status = 'FAIL')       as failed,
  count(*) filter (where x.status = 'BLOCKED')    as blocked,
  round(100.0 * count(*) filter (where x.status = 'PASS') / nullif(count(*), 0), 1) as pass_pct
from public.test_runner_runs r
join public.test_runner_results x on x.run_uuid = r.id
group by r.school_id, r.run_id, r.module, r.run_by, r.started_at;

revoke all on public.test_runner_run_summary from anon, authenticated;
