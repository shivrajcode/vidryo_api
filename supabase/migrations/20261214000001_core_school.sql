-- =====================================================================
-- 0001 CORE: tenants, users, academics, attendance, exams, homework,
-- fees, notices. Owner: team lead (Shivraj). Shared by every intern.
-- Every tenant-owned table carries school_id so queries can always be
-- scoped to one school.
-- =====================================================================

create extension if not exists pgcrypto;

-- ---------- enums ----------
create type public.app_role as enum (
  'super_admin',   -- platform owner, sees every school (cost meter)
  'school_admin',
  'teacher',
  'staff',         -- transport, reception, library, canteen (see staff_members.department)
  'accountant',
  'parent',
  'student'
);

create type public.attendance_status as enum ('present', 'absent', 'late', 'excused');
create type public.invoice_status    as enum ('unpaid', 'partial', 'paid', 'waived');
create type public.language_code     as enum ('en', 'ne', 'roman_ne');

-- ---------- updated_at helper ----------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- ---------- tenants ----------
create table public.schools (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  code        text not null unique,
  address     text,
  phone       text,
  is_active   boolean not null default true,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

-- ---------- users (1:1 with auth.users) ----------
create table public.profiles (
  id          uuid primary key references auth.users (id) on delete cascade,
  school_id   uuid references public.schools (id) on delete cascade,
  role        public.app_role not null,
  full_name   text not null,
  phone       text,
  preferred_language public.language_code not null default 'en',
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  constraint profiles_school_required check (role = 'super_admin' or school_id is not null)
);
create index profiles_school_idx on public.profiles (school_id, role);

-- ---------- staff (teachers + non-teaching, used by HR/payroll) ----------
create table public.staff_members (
  id            uuid primary key default gen_random_uuid(),
  school_id     uuid not null references public.schools (id) on delete cascade,
  profile_id    uuid unique references public.profiles (id) on delete set null,
  full_name     text not null,
  designation   text not null,
  department    text not null default 'teaching'
                check (department in ('teaching','admin','accounts','transport','reception','library','canteen','other')),
  basic_salary  numeric(12,2) not null default 0 check (basic_salary >= 0),
  joined_on     date,
  is_active     boolean not null default true,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now()
);
create index staff_members_school_idx on public.staff_members (school_id, department);

-- ---------- academics ----------
create table public.classes (
  id                uuid primary key default gen_random_uuid(),
  school_id         uuid not null references public.schools (id) on delete cascade,
  name              text not null,          -- e.g. "Grade 8"
  section           text not null default 'A',
  academic_year     text not null,          -- e.g. "2083"
  class_teacher_id  uuid references public.staff_members (id) on delete set null,
  created_at        timestamptz not null default now(),
  unique (school_id, name, section, academic_year)
);

create table public.subjects (
  id         uuid primary key default gen_random_uuid(),
  school_id  uuid not null references public.schools (id) on delete cascade,
  name       text not null,
  code       text,
  unique (school_id, name)
);

create table public.class_subjects (
  id          uuid primary key default gen_random_uuid(),
  school_id   uuid not null references public.schools (id) on delete cascade,
  class_id    uuid not null references public.classes (id) on delete cascade,
  subject_id  uuid not null references public.subjects (id) on delete cascade,
  teacher_id  uuid references public.staff_members (id) on delete set null,
  unique (class_id, subject_id)
);

create table public.timetable_slots (
  id          uuid primary key default gen_random_uuid(),
  school_id   uuid not null references public.schools (id) on delete cascade,
  class_id    uuid not null references public.classes (id) on delete cascade,
  subject_id  uuid not null references public.subjects (id) on delete cascade,
  teacher_id  uuid references public.staff_members (id) on delete set null,
  weekday     smallint not null check (weekday between 1 and 7),  -- 1 = Sunday
  period      smallint not null check (period between 1 and 12),
  start_time  time,
  end_time    time,
  unique (class_id, weekday, period)
);
create index timetable_teacher_idx on public.timetable_slots (teacher_id, weekday);

create table public.students (
  id             uuid primary key default gen_random_uuid(),
  school_id      uuid not null references public.schools (id) on delete cascade,
  class_id       uuid references public.classes (id) on delete set null,
  profile_id     uuid unique references public.profiles (id) on delete set null,
  student_code   text not null,             -- school-issued ID (must be masked before AI)
  full_name      text not null,             -- must be masked before AI
  roll_no        integer,
  gender         text check (gender in ('male','female','other')),
  date_of_birth  date,
  is_active      boolean not null default true,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (school_id, student_code)
);
create index students_class_idx on public.students (class_id);

create table public.parent_students (
  parent_profile_id  uuid not null references public.profiles (id) on delete cascade,
  student_id         uuid not null references public.students (id) on delete cascade,
  school_id          uuid not null references public.schools (id) on delete cascade,
  relation           text not null default 'guardian',
  primary key (parent_profile_id, student_id)
);
create index parent_students_student_idx on public.parent_students (student_id);

-- ---------- attendance ----------
create table public.attendance_records (
  id          uuid primary key default gen_random_uuid(),
  school_id   uuid not null references public.schools (id) on delete cascade,
  student_id  uuid not null references public.students (id) on delete cascade,
  class_id    uuid not null references public.classes (id) on delete cascade,
  date        date not null,
  status      public.attendance_status not null,
  marked_by   uuid references public.profiles (id) on delete set null,
  marked_at   timestamptz not null default now(),
  unique (student_id, date)
);
create index attendance_class_date_idx on public.attendance_records (class_id, date);
create index attendance_school_date_idx on public.attendance_records (school_id, date);

-- ---------- exams ----------
create table public.exams (
  id             uuid primary key default gen_random_uuid(),
  school_id      uuid not null references public.schools (id) on delete cascade,
  name           text not null,             -- e.g. "First Terminal"
  academic_year  text not null,
  start_date     date,
  end_date       date,
  created_at     timestamptz not null default now()
);

create table public.exam_results (
  id              uuid primary key default gen_random_uuid(),
  school_id       uuid not null references public.schools (id) on delete cascade,
  exam_id         uuid not null references public.exams (id) on delete cascade,
  student_id      uuid not null references public.students (id) on delete cascade,
  subject_id      uuid not null references public.subjects (id) on delete cascade,
  marks_obtained  numeric(5,2) not null check (marks_obtained >= 0),
  full_marks      numeric(5,2) not null default 100 check (full_marks > 0),
  grade           text,
  unique (exam_id, student_id, subject_id),
  check (marks_obtained <= full_marks)
);
create index exam_results_student_idx on public.exam_results (student_id);

-- ---------- homework ----------
create table public.assignments (
  id           uuid primary key default gen_random_uuid(),
  school_id    uuid not null references public.schools (id) on delete cascade,
  class_id     uuid not null references public.classes (id) on delete cascade,
  subject_id   uuid references public.subjects (id) on delete set null,
  title        text not null,
  description  text,
  assigned_by  uuid references public.staff_members (id) on delete set null,
  assigned_on  date not null default current_date,
  due_date     date not null,
  created_at   timestamptz not null default now()
);
create index assignments_class_due_idx on public.assignments (class_id, due_date);

create table public.assignment_submissions (
  id             uuid primary key default gen_random_uuid(),
  school_id      uuid not null references public.schools (id) on delete cascade,
  assignment_id  uuid not null references public.assignments (id) on delete cascade,
  student_id     uuid not null references public.students (id) on delete cascade,
  status         text not null default 'submitted' check (status in ('submitted','late','missing')),
  submitted_at   timestamptz,
  marks          numeric(5,2),
  unique (assignment_id, student_id)
);

-- ---------- fees ----------
create table public.fee_invoices (
  id          uuid primary key default gen_random_uuid(),
  school_id   uuid not null references public.schools (id) on delete cascade,
  student_id  uuid not null references public.students (id) on delete cascade,
  title       text not null,                -- e.g. "Monthly fee - Poush"
  amount      numeric(12,2) not null check (amount >= 0),
  issued_on   date not null default current_date,
  due_date    date not null,
  status      public.invoice_status not null default 'unpaid',
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index fee_invoices_school_status_idx on public.fee_invoices (school_id, status, due_date);
create index fee_invoices_student_idx on public.fee_invoices (student_id);

create table public.fee_payments (
  id          uuid primary key default gen_random_uuid(),
  school_id   uuid not null references public.schools (id) on delete cascade,
  invoice_id  uuid not null references public.fee_invoices (id) on delete cascade,
  amount      numeric(12,2) not null check (amount > 0),
  paid_on     date not null default current_date,
  method      text not null default 'cash' check (method in ('cash','bank','esewa','khalti','fonepay','other')),
  reference   text,
  created_at  timestamptz not null default now()
);
create index fee_payments_invoice_idx on public.fee_payments (invoice_id);

-- ---------- notices ----------
create table public.notices (
  id            uuid primary key default gen_random_uuid(),
  school_id     uuid not null references public.schools (id) on delete cascade,
  title         text not null,
  body          text not null,
  audience      text not null default 'all' check (audience in ('all','parents','students','teachers','staff')),
  class_id      uuid references public.classes (id) on delete cascade,  -- null = whole school
  published_at  timestamptz not null default now(),
  created_by    uuid references public.profiles (id) on delete set null
);
create index notices_school_published_idx on public.notices (school_id, published_at desc);

-- ---------- updated_at triggers ----------
create trigger schools_updated_at       before update on public.schools       for each row execute function public.set_updated_at();
create trigger profiles_updated_at      before update on public.profiles      for each row execute function public.set_updated_at();
create trigger staff_members_updated_at before update on public.staff_members for each row execute function public.set_updated_at();
create trigger students_updated_at      before update on public.students      for each row execute function public.set_updated_at();
create trigger fee_invoices_updated_at  before update on public.fee_invoices  for each row execute function public.set_updated_at();
