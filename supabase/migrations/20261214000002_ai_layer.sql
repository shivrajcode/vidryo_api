-- =====================================================================
-- 0002 AI LAYER: routing, permissions, usage log, cost meter,
-- report-card comments. Owner: Shivraj.
-- ai_requests is SHARED: every intern logs every AI request here
-- (who asked, which feature, tokens, cost, time, result).
-- =====================================================================

create type public.ai_route          as enum ('no_ai', 'rule_based', 'ai');
create type public.ai_request_status as enum ('success', 'error', 'blocked_permission', 'blocked_limit');
-- shared by every "human approves before it goes out" workflow
create type public.draft_status      as enum ('draft', 'approved', 'rejected', 'sent', 'printed');

-- ---------- model price list (cost is computed in code from this) ----------
create table public.ai_models (
  id                      text primary key,            -- e.g. 'anthropic/claude-haiku-5-5'
  provider                text not null,
  model                   text not null,
  input_cost_per_mtok     numeric(10,4) not null,      -- USD per 1M input tokens
  output_cost_per_mtok    numeric(10,4) not null,      -- USD per 1M output tokens
  is_active               boolean not null default true,
  created_at              timestamptz not null default now()
);

-- ---------- tool registry: one row per AI feature in Vidyro ----------
create table public.ai_tools (
  key            text primary key,                     -- e.g. 'report_card_comment'
  name           text not null,
  module         text not null,                        -- owning intern module
  description    text,
  default_route  public.ai_route not null default 'ai',
  is_active      boolean not null default true
);

-- ---------- which role may use which tool ----------
create table public.ai_role_permissions (
  role      public.app_role not null,
  tool_key  text not null references public.ai_tools (key) on delete cascade,
  allowed   boolean not null default true,
  primary key (role, tool_key)
);

-- ---------- per-school usage limits (set by SuperAdmin) ----------
create table public.school_ai_limits (
  school_id              uuid primary key references public.schools (id) on delete cascade,
  monthly_cost_limit_usd numeric(10,2) not null default 10.00,
  monthly_request_limit  integer not null default 5000,
  daily_request_limit    integer not null default 500,
  alert_threshold_pct    smallint not null default 80 check (alert_threshold_pct between 1 and 100),
  hard_block             boolean not null default true,  -- block AI calls once limit is hit
  updated_at             timestamptz not null default now()
);
create trigger school_ai_limits_updated_at before update on public.school_ai_limits
  for each row execute function public.set_updated_at();

-- ---------- the AI request log ----------
create table public.ai_requests (
  id              uuid primary key default gen_random_uuid(),
  school_id       uuid references public.schools (id) on delete cascade,
  user_id         uuid references public.profiles (id) on delete set null,
  role            public.app_role,
  tool_key        text references public.ai_tools (key) on delete set null,
  module          text not null,                       -- which intern module made the call
  route           public.ai_route not null,
  model_id        text references public.ai_models (id) on delete set null,
  input_tokens    integer not null default 0 check (input_tokens >= 0),
  output_tokens   integer not null default 0 check (output_tokens >= 0),
  cost_usd        numeric(12,6) not null default 0 check (cost_usd >= 0),
  latency_ms      integer,
  status          public.ai_request_status not null,
  error_message   text,
  pii_masked      boolean not null default false,      -- true once names/IDs were masked
  request_summary text,                                -- MASKED text only, never raw names/IDs
  result_summary  text,
  created_at      timestamptz not null default now()
);
create index ai_requests_school_time_idx on public.ai_requests (school_id, created_at desc);
create index ai_requests_tool_time_idx   on public.ai_requests (tool_key, created_at desc);
create index ai_requests_module_time_idx on public.ai_requests (module, created_at desc);

-- ---------- cost meter views (SuperAdmin dashboard) ----------
create view public.ai_usage_school_month
with (security_invoker = true) as
select
  r.school_id,
  date_trunc('month', r.created_at)::date                 as month,
  count(*)                                                 as total_requests,
  count(*) filter (where r.route = 'ai')                   as ai_calls,
  count(*) filter (where r.route = 'rule_based')           as rule_based_calls,
  count(*) filter (where r.route = 'no_ai')                as no_ai_calls,
  count(*) filter (where r.status in ('blocked_permission', 'blocked_limit'))         as blocked_requests,
  sum(r.input_tokens + r.output_tokens)                    as total_tokens,
  sum(r.cost_usd)                                          as total_cost_usd,
  l.monthly_cost_limit_usd,
  round(100 * sum(r.cost_usd) / nullif(l.monthly_cost_limit_usd, 0), 1) as pct_of_cost_limit
from public.ai_requests r
left join public.school_ai_limits l on l.school_id = r.school_id
group by r.school_id, date_trunc('month', r.created_at), l.monthly_cost_limit_usd;

create view public.ai_usage_tool_month
with (security_invoker = true) as
select
  school_id,
  tool_key,
  module,
  date_trunc('month', created_at)::date as month,
  count(*)                              as requests,
  sum(input_tokens + output_tokens)     as total_tokens,
  sum(cost_usd)                         as total_cost_usd,
  round(avg(latency_ms))                as avg_latency_ms
from public.ai_requests
group by school_id, tool_key, module, date_trunc('month', created_at);

-- ---------- report-card comments ----------
-- facts = numbers computed by code (averages, trend, attendance %),
-- ai_draft = text from AI, final_text = what the teacher approved.
create table public.report_card_comments (
  id             uuid primary key default gen_random_uuid(),
  school_id      uuid not null references public.schools (id) on delete cascade,
  student_id     uuid not null references public.students (id) on delete cascade,
  exam_id        uuid not null references public.exams (id) on delete cascade,
  facts          jsonb not null,
  ai_draft       text,
  final_text     text,
  status         public.draft_status not null default 'draft',
  ai_request_id  uuid references public.ai_requests (id) on delete set null,
  generated_by   uuid references public.profiles (id) on delete set null,
  approved_by    uuid references public.profiles (id) on delete set null,
  approved_at    timestamptz,
  printed_at     timestamptz,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (student_id, exam_id),
  -- cannot be approved or printed without a teacher and final text
  constraint rcc_approval_required check (
    status not in ('approved', 'printed')
    or (approved_by is not null and approved_at is not null and final_text is not null)
  ),
  constraint rcc_print_after_approval check (status <> 'printed' or printed_at is not null)
);
create index rcc_school_exam_idx on public.report_card_comments (school_id, exam_id, status);
create trigger report_card_comments_updated_at before update on public.report_card_comments
  for each row execute function public.set_updated_at();
