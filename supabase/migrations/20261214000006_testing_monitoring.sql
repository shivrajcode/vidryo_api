-- =====================================================================
-- 0006 TESTING + MONITORING. Owner: Raj Krishna (shared test runner,
-- performance numbers). Samir adds the multilingual question set here.
-- Every Vidyro intern stores their 10+ Week-1 test cases in test_cases
-- and records each pass/fail in test_runs.
-- AI usage/cost/latency monitoring reads public.ai_requests (0002).
-- =====================================================================

create table public.test_cases (
  id           uuid primary key default gen_random_uuid(),
  module       text not null,                 -- 'ai_layer','assistant','operations','finance_hr',...
  owner        text not null,                 -- intern name
  name         text not null,
  language     public.language_code not null default 'en',
  role         public.app_role,               -- role the test runs as
  input        text not null,
  expected     text not null,                 -- expected behaviour / answer
  tags         text[] not null default '{}',
  is_active    boolean not null default true,
  created_at   timestamptz not null default now(),
  unique (module, name, language)
);

create table public.test_runs (
  id             uuid primary key default gen_random_uuid(),
  test_case_id   uuid not null references public.test_cases (id) on delete cascade,
  run_label      text not null,               -- e.g. 'week2-day3'
  passed         boolean not null,
  actual_output  text,
  latency_ms     integer,
  ai_request_id  uuid references public.ai_requests (id) on delete set null,
  run_by         text,
  notes          text,
  run_at         timestamptz not null default now()
);
create index test_runs_case_idx  on public.test_runs (test_case_id, run_at desc);
create index test_runs_label_idx on public.test_runs (run_label);

create view public.test_results_summary
with (security_invoker = true) as
select
  tc.module,
  tc.owner,
  tr.run_label,
  count(*)                          as total,
  count(*) filter (where tr.passed) as passed,
  count(*) filter (where not tr.passed) as failed,
  round(100.0 * count(*) filter (where tr.passed) / count(*), 1) as pass_pct
from public.test_runs tr
join public.test_cases tc on tc.id = tr.test_case_id
group by tc.module, tc.owner, tr.run_label;

create table public.perf_measurements (
  id            uuid primary key default gen_random_uuid(),
  run_label     text not null,
  environment   text not null check (environment in ('local','staging')),  -- never production
  endpoint      text not null,
  method        text not null default 'GET',
  sample_count  integer not null check (sample_count > 0),
  p50_ms        numeric(10,2),
  p95_ms        numeric(10,2),
  p99_ms        numeric(10,2),
  error_rate    numeric(5,4) check (error_rate between 0 and 1),
  approved_by   text,                         -- written approval for load tests
  notes         text,
  measured_at   timestamptz not null default now()
);
create index perf_endpoint_idx on public.perf_measurements (endpoint, measured_at desc);
