-- 0016 LOCK DEMO LOGINS. Owner: Shivraj.
-- The database is shared by everyone's computer and the live site, so changing a
-- demo password locks the whole team out. Old copies of scripts/seed_demo.py do that
-- on every run. This refuses any change to the email or password of the demo logins.
-- Real accounts are not affected.
--
-- To change the demo password on purpose:
--   drop trigger lock_demo_logins on auth.users;
--   ...change the password, then run this file again.

create or replace function public.lock_demo_logins() returns trigger
language plpgsql set search_path = '' as $$
begin
  raise exception 'The demo login % is locked: its email and password are shared by the whole team. Use the shared DEMO_PASSWORD.', old.email;
end;
$$;

revoke all on function public.lock_demo_logins() from public, anon, authenticated;

drop trigger if exists lock_demo_logins on auth.users;
create trigger lock_demo_logins
before update on auth.users
for each row
when (
  old.email in (
    'superadmin@vidyro.test', 'admin@vidyro.test', 'teacher@vidyro.test', 'accountant@vidyro.test',
    'staff@vidyro.test', 'parent@vidyro.test', 'student@vidyro.test', 'adminb@vidyro.test'
  )
  and (old.encrypted_password is distinct from new.encrypted_password or old.email is distinct from new.email)
)
execute function public.lock_demo_logins();
