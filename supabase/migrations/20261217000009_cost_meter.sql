-- =====================================================================
-- 0009 COST METER: per-school and per-tool usage for one month
-- (Nepal time), including schools with no usage yet. Owner: Shivraj.
-- Limits fall back to the school_ai_limits column defaults when a school
-- has no row yet.
-- =====================================================================

create or replace function public.ai_cost_meter(p_month date default null)
returns table (
  school_id              uuid,
  school_name            text,
  school_code            text,
  month                  date,
  total_requests         bigint,
  ai_calls               bigint,
  rule_based_calls       bigint,
  no_ai_calls            bigint,
  blocked_requests       bigint,
  error_requests         bigint,
  input_tokens           bigint,
  output_tokens          bigint,
  total_cost_usd         numeric,
  avg_latency_ms         numeric,
  today_ai_calls         bigint,
  monthly_cost_limit_usd numeric,
  monthly_request_limit  integer,
  daily_request_limit    integer,
  alert_threshold_pct    smallint,
  hard_block             boolean
)
language sql
stable
set search_path = ''
as $$
  with b as (
    select
      coalesce(date_trunc('month', p_month::timestamp),
               date_trunc('month', now() at time zone 'Asia/Kathmandu')) as m_local,
      date_trunc('day', now() at time zone 'Asia/Kathmandu')             as d_local
  ), w as (
    select
      m_local::date                                         as month,
      m_local at time zone 'Asia/Kathmandu'                 as m_start,
      (m_local + interval '1 month') at time zone 'Asia/Kathmandu' as m_end,
      d_local at time zone 'Asia/Kathmandu'                 as d_start
    from b
  )
  select
    s.id, s.name, s.code, w.month,
    count(r.id),
    count(r.id) filter (where r.route = 'ai' and r.status in ('success', 'error')),
    count(r.id) filter (where r.route = 'rule_based' and r.status = 'success'),
    count(r.id) filter (where r.route = 'no_ai' and r.status = 'success'),
    count(r.id) filter (where r.status in ('blocked_permission', 'blocked_limit')),
    count(r.id) filter (where r.status = 'error'),
    coalesce(sum(r.input_tokens), 0)::bigint,
    coalesce(sum(r.output_tokens), 0)::bigint,
    coalesce(sum(r.cost_usd), 0),
    round(avg(r.latency_ms) filter (where r.route = 'ai' and r.status = 'success')),
    count(r.id) filter (where r.route = 'ai' and r.status in ('success', 'error') and r.created_at >= w.d_start),
    coalesce(l.monthly_cost_limit_usd, 10.00),
    coalesce(l.monthly_request_limit, 5000),
    coalesce(l.daily_request_limit, 500),
    coalesce(l.alert_threshold_pct, 80::smallint),
    coalesce(l.hard_block, true)
  from public.schools s
  cross join w
  left join public.ai_requests r
    on r.school_id = s.id and r.created_at >= w.m_start and r.created_at < w.m_end
  left join public.school_ai_limits l on l.school_id = s.id
  group by s.id, s.name, s.code, w.month, w.d_start,
           l.monthly_cost_limit_usd, l.monthly_request_limit, l.daily_request_limit,
           l.alert_threshold_pct, l.hard_block
  order by s.name;
$$;

-- p_school_id null = whole platform
create or replace function public.ai_cost_meter_tools(p_school_id uuid default null, p_month date default null)
returns table (
  tool_key        text,
  module          text,
  total_requests  bigint,
  ai_calls        bigint,
  blocked_requests bigint,
  error_requests  bigint,
  input_tokens    bigint,
  output_tokens   bigint,
  total_cost_usd  numeric,
  avg_latency_ms  numeric
)
language sql
stable
set search_path = ''
as $$
  with b as (
    select coalesce(date_trunc('month', p_month::timestamp),
                    date_trunc('month', now() at time zone 'Asia/Kathmandu')) as m_local
  ), w as (
    select m_local at time zone 'Asia/Kathmandu' as m_start,
           (m_local + interval '1 month') at time zone 'Asia/Kathmandu' as m_end
    from b
  )
  select
    coalesce(r.tool_key, '(unknown)'),
    r.module,
    count(*),
    count(*) filter (where r.route = 'ai' and r.status in ('success', 'error')),
    count(*) filter (where r.status in ('blocked_permission', 'blocked_limit')),
    count(*) filter (where r.status = 'error'),
    coalesce(sum(r.input_tokens), 0)::bigint,
    coalesce(sum(r.output_tokens), 0)::bigint,
    coalesce(sum(r.cost_usd), 0),
    round(avg(r.latency_ms) filter (where r.route = 'ai' and r.status = 'success'))
  from public.ai_requests r
  cross join w
  where r.created_at >= w.m_start and r.created_at < w.m_end
    and (p_school_id is null or r.school_id = p_school_id)
  group by r.tool_key, r.module
  order by 9 desc, 3 desc;
$$;

revoke execute on function public.ai_cost_meter(date) from public, anon, authenticated;
revoke execute on function public.ai_cost_meter_tools(uuid, date) from public, anon, authenticated;
grant execute on function public.ai_cost_meter(date) to service_role;
grant execute on function public.ai_cost_meter_tools(uuid, date) to service_role;
