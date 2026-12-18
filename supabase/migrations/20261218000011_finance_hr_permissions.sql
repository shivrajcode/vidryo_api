-- Extra Finance/HR role permissions for Rojesh's Week 2 build.
-- Accountant can also use the HR assistant (payroll check / leave cover drafts).

insert into public.ai_role_permissions (role, tool_key, allowed)
values
  ('accountant', 'hr_assistant', true)
on conflict (role, tool_key) do nothing;
