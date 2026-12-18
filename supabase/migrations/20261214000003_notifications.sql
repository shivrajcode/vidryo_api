-- =====================================================================
-- 0003 NOTIFICATIONS. Owner: Samir (rules: attendance not marked,
-- student absent, fee due). Anuj also writes missed-boarding,
-- unauthorized-pickup and allergen alerts here.
-- "No duplicate messages" is enforced by unique (school_id, dedupe_key).
-- Build dedupe_key in code, e.g. 'student_absent:<student_id>:<date>:<recipient_id>'.
-- The parent/student assistant reads the core tables; it needs no table of its own.
-- =====================================================================

create type public.notification_type as enum (
  'attendance_not_marked',
  'student_absent',
  'fee_due',
  'missed_boarding',
  'unauthorized_pickup',
  'allergen_alert',
  'other'
);
create type public.notification_status as enum ('pending', 'sent', 'failed', 'cancelled');

create table public.notifications (
  id                    uuid primary key default gen_random_uuid(),
  school_id             uuid not null references public.schools (id) on delete cascade,
  type                  public.notification_type not null,
  recipient_profile_id  uuid references public.profiles (id) on delete cascade,
  student_id            uuid references public.students (id) on delete cascade,
  class_id              uuid references public.classes (id) on delete cascade,
  title                 text not null,
  body                  text not null,
  language              public.language_code not null default 'en',
  channel               text not null default 'in_app' check (channel in ('in_app','sms','email','push')),
  dedupe_key            text not null,
  status                public.notification_status not null default 'pending',
  payload               jsonb not null default '{}'::jsonb,
  created_at            timestamptz not null default now(),
  sent_at               timestamptz,
  read_at               timestamptz,
  unique (school_id, dedupe_key)
);
create index notifications_recipient_idx on public.notifications (recipient_profile_id, created_at desc);
create index notifications_school_type_idx on public.notifications (school_id, type, created_at desc);
