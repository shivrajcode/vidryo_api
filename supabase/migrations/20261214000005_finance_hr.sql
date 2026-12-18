-- =====================================================================
-- 0005 FINANCE + HR DRAFTS. Owner: Rojesh.
-- Everything here is DRAFT-ONLY until a human approves.
-- Accounting totals are computed by code and stored in computed_totals;
-- AI only writes wording (drafts.content).
-- Fee defaulters are a query over fee_invoices/fee_payments (no table).
-- =====================================================================

-- ---------- generic approval queue (also usable by other modules) ----------
create table public.drafts (
  id               uuid primary key default gen_random_uuid(),
  school_id        uuid not null references public.schools (id) on delete cascade,
  module           text not null,                 -- 'finance', 'hr', 'notifications', ...
  draft_type       text not null check (draft_type in
                     ('fee_reminder','voucher','bank_match','payroll_check','leave_impact','substitute_cover','other')),
  target_type      text,                          -- e.g. 'student', 'fee_invoice', 'payroll_run'
  target_id        uuid,
  content          jsonb not null,                -- AI/rule text + fields
  computed_totals  jsonb,                         -- numbers from code, never from AI
  status           public.draft_status not null default 'draft',
  ai_request_id    uuid references public.ai_requests (id) on delete set null,
  created_by       uuid references public.profiles (id) on delete set null,
  reviewed_by      uuid references public.profiles (id) on delete set null,
  reviewed_at      timestamptz,
  review_note      text,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now(),
  constraint drafts_review_required check (
    status in ('draft') or (reviewed_by is not null and reviewed_at is not null)
  )
);
create index drafts_queue_idx on public.drafts (school_id, module, status, created_at desc);
create trigger drafts_updated_at before update on public.drafts
  for each row execute function public.set_updated_at();

-- ---------- bank reconciliation ----------
create table public.bank_transactions (
  id                  uuid primary key default gen_random_uuid(),
  school_id           uuid not null references public.schools (id) on delete cascade,
  txn_date            date not null,
  amount              numeric(12,2) not null,
  description         text,
  reference           text,
  matched_payment_id  uuid references public.fee_payments (id) on delete set null,
  match_status        text not null default 'unmatched' check (match_status in ('unmatched','suggested','confirmed')),
  match_confidence    numeric(4,3) check (match_confidence between 0 and 1),
  imported_at         timestamptz not null default now()
);
create index bank_txn_school_status_idx on public.bank_transactions (school_id, match_status, txn_date);

-- ---------- HR: leave ----------
create table public.staff_leaves (
  id           uuid primary key default gen_random_uuid(),
  school_id    uuid not null references public.schools (id) on delete cascade,
  staff_id     uuid not null references public.staff_members (id) on delete cascade,
  start_date   date not null,
  end_date     date not null,
  leave_type   text not null default 'casual' check (leave_type in ('casual','sick','annual','unpaid','other')),
  status       text not null default 'pending' check (status in ('pending','approved','rejected')),
  reason       text,
  approved_by  uuid references public.profiles (id) on delete set null,
  created_at   timestamptz not null default now(),
  check (end_date >= start_date)
);
create index staff_leaves_dates_idx on public.staff_leaves (school_id, start_date, end_date);

-- ---------- HR: payroll ----------
create table public.payroll_runs (
  id            uuid primary key default gen_random_uuid(),
  school_id     uuid not null references public.schools (id) on delete cascade,
  month         date not null check (extract(day from month) = 1),  -- first day of month
  status        text not null default 'draft' check (status in ('draft','checked','approved','paid')),
  check_report  jsonb,                           -- issues found by the pre-payroll check
  prepared_by   uuid references public.profiles (id) on delete set null,
  approved_by   uuid references public.profiles (id) on delete set null,
  approved_at   timestamptz,
  created_at    timestamptz not null default now(),
  unique (school_id, month)
);

create table public.payroll_items (
  id               uuid primary key default gen_random_uuid(),
  school_id        uuid not null references public.schools (id) on delete cascade,
  payroll_run_id   uuid not null references public.payroll_runs (id) on delete cascade,
  staff_id         uuid not null references public.staff_members (id) on delete cascade,
  basic            numeric(12,2) not null default 0,
  allowances       numeric(12,2) not null default 0,
  deductions       numeric(12,2) not null default 0,
  leave_deduction  numeric(12,2) not null default 0,
  net_pay          numeric(12,2) generated always as (basic + allowances - deductions - leave_deduction) stored,
  unique (payroll_run_id, staff_id)
);

-- ---------- HR: substitute cover ----------
create table public.substitute_assignments (
  id                   uuid primary key default gen_random_uuid(),
  school_id            uuid not null references public.schools (id) on delete cascade,
  leave_id             uuid references public.staff_leaves (id) on delete cascade,
  timetable_slot_id    uuid not null references public.timetable_slots (id) on delete cascade,
  date                 date not null,
  substitute_staff_id  uuid references public.staff_members (id) on delete set null,
  status               public.draft_status not null default 'draft',
  approved_by          uuid references public.profiles (id) on delete set null,
  created_at           timestamptz not null default now(),
  unique (timetable_slot_id, date)
);
