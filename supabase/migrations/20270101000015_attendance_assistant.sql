-- 0015 ATTENDANCE. Owner: Shivraj.
-- Lets teachers and school admins ask the assistant about attendance.
-- Marking attendance uses the existing attendance_records table; no table changes.

insert into public.ai_tools (key, name, module, description, default_route) values
  ('attendance_assistant', 'Attendance assistant', 'attendance',
   'Answers attendance questions about the classes a teacher or admin manages', 'ai')
on conflict (key) do nothing;

insert into public.ai_role_permissions (role, tool_key, allowed) values
  ('teacher',      'attendance_assistant', true),
  ('school_admin', 'attendance_assistant', true)
on conflict (role, tool_key) do nothing;
