-- =====================================================================
-- 0008 AI GATEWAY: usage snapshot function + reference data
-- (model price list, tool registry, default role permissions).
-- Owner: Shivraj.
-- =====================================================================

-- ---------- usage snapshot used for limit checks ----------
-- Day/month boundaries follow Nepal time. Counts only real AI calls
-- (route = 'ai', not blocked); cost includes everything logged.
create or replace function public.ai_usage_snapshot(p_school_id uuid)
returns table (month_cost_usd numeric, month_ai_requests bigint, day_ai_requests bigint)
language sql
stable
set search_path = ''
as $$
  with bounds as (
    select
      (date_trunc('month', now() at time zone 'Asia/Kathmandu') at time zone 'Asia/Kathmandu') as month_start,
      (date_trunc('day',   now() at time zone 'Asia/Kathmandu') at time zone 'Asia/Kathmandu') as day_start
  )
  select
    coalesce(sum(r.cost_usd), 0)                                                          as month_cost_usd,
    count(*) filter (where r.route = 'ai' and r.status in ('success', 'error'))           as month_ai_requests,
    count(*) filter (where r.route = 'ai' and r.status in ('success', 'error')
                       and r.created_at >= b.day_start)                                    as day_ai_requests
  from bounds b
  left join public.ai_requests r
    on r.school_id = p_school_id
   and r.created_at >= b.month_start
  group by b.month_start, b.day_start;
$$;

revoke execute on function public.ai_usage_snapshot(uuid) from public, anon, authenticated;
grant execute on function public.ai_usage_snapshot(uuid) to service_role;

-- ---------- model price list ----------
-- NVIDIA API catalog (integrate.api.nvidia.com) is free development credit,
-- so price is 0. Set real USD per 1M tokens before moving to a paid endpoint.
insert into public.ai_models (id, provider, model, input_cost_per_mtok, output_cost_per_mtok)
values ('nvidia/nemotron-3.5-lightning-30b-a3b', 'nvidia_nim', 'nvidia/nemotron-3.5-lightning-30b-a3b', 0, 0)
on conflict (id) do nothing;

-- ---------- tool registry ----------
-- default_route is the HIGHEST route a tool may use:
--   no_ai      -> answered by code only, never sent to AI
--   rule_based -> code or rules only, never sent to AI
--   ai         -> may escalate to an AI call
insert into public.ai_tools (key, name, module, description, default_route) values
  ('ai_playground',            'AI playground',                 'ai_layer',      'Gateway demo / smoke test',                               'ai'),
  ('report_card_comment',      'Report-card comment writer',    'ai_layer',      'Writes comment text from code-computed facts',            'ai'),
  ('parent_student_assistant', 'Parent and student assistant',  'assistant',     'Answers about own attendance, fees, homework, exams',     'ai'),
  ('notification_rules',       'Notification rules',            'notifications', 'Attendance not marked, absence, fee due',                 'rule_based'),
  ('transport_assistant',      'Transport assistant',           'operations',    'Missed boarding, bus arrival estimate',                   'rule_based'),
  ('reception_pickup_check',   'Reception pickup check',        'operations',    'Unauthorized or unusual pickup alerts',                   'rule_based'),
  ('library_search',           'Library search',                'operations',    'Book search',                                             'no_ai'),
  ('canteen_allergen_check',   'Canteen allergen check',        'operations',    'Allergen alert for canteen orders',                       'rule_based'),
  ('finance_assistant',        'Finance draft assistant',       'finance_hr',    'Fee defaulters, reminder/voucher drafts, bank matching',  'ai'),
  ('hr_assistant',             'HR draft assistant',            'finance_hr',    'Payroll check, leave impact, substitute cover',           'ai')
on conflict (key) do nothing;

-- ---------- default role permissions (super_admin is always allowed in code) ----------
insert into public.ai_role_permissions (role, tool_key, allowed)
select r.role::public.app_role, r.tool_key, true
from (values
  ('school_admin', 'ai_playground'),
  ('teacher',      'ai_playground'),

  ('teacher',      'report_card_comment'),
  ('school_admin', 'report_card_comment'),

  ('parent',       'parent_student_assistant'),
  ('student',      'parent_student_assistant'),

  ('school_admin', 'notification_rules'),
  ('teacher',      'notification_rules'),

  ('parent',       'transport_assistant'),
  ('student',      'transport_assistant'),
  ('teacher',      'transport_assistant'),
  ('staff',        'transport_assistant'),
  ('school_admin', 'transport_assistant'),

  ('staff',        'reception_pickup_check'),
  ('school_admin', 'reception_pickup_check'),

  ('student',      'library_search'),
  ('parent',       'library_search'),
  ('teacher',      'library_search'),
  ('staff',        'library_search'),
  ('school_admin', 'library_search'),

  ('staff',        'canteen_allergen_check'),
  ('parent',       'canteen_allergen_check'),
  ('school_admin', 'canteen_allergen_check'),

  ('accountant',   'finance_assistant'),
  ('school_admin', 'finance_assistant'),

  ('school_admin', 'hr_assistant')
) as r(role, tool_key)
on conflict (role, tool_key) do nothing;
