
-- SQL Title: Create Library Borrowing Requests

-- Store student requests separately from actual issued loans.
create table public.library_borrow_requests (
  id              uuid primary key default gen_random_uuid(),
  school_id       uuid not null references public.schools (id) on delete cascade,
  book_id         uuid not null references public.library_books (id) on delete cascade,
  student_id      uuid not null references public.students (id) on delete cascade,

  status          text not null default 'pending'
                  check (status in (
                    'pending',
                    'approved',
                    'rejected',
                    'issued',
                    'cancelled'
                  )),

  requested_at    timestamptz not null default now(),
  reviewed_by     uuid references public.profiles (id) on delete set null,
  reviewed_at     timestamptz,
  review_note     text,

  issued_loan_id  uuid unique
                  references public.library_loans (id) on delete set null
);

-- Indexes for school, student and staff request views.
create index library_borrow_requests_school_idx
  on public.library_borrow_requests (school_id, requested_at desc);

create index library_borrow_requests_student_idx
  on public.library_borrow_requests (student_id, requested_at desc);

create index library_borrow_requests_status_idx
  on public.library_borrow_requests (school_id, status);

-- Prevent duplicate pending requests for the same book and student.
create unique index library_borrow_requests_pending_unique
  on public.library_borrow_requests (school_id, book_id, student_id)
  where status = 'pending';


-- SQL Title: Validate Library Borrowing Request Availability and School Scope

create or replace function public.validate_library_borrow_request_school()
returns trigger
language plpgsql
as $$
declare
  book_available integer;
begin
  -- Verify the book belongs to the selected school.
  select available_copies
  into book_available
  from public.library_books
  where id = new.book_id
    and school_id = new.school_id;

  if not found then
    raise exception 'Book does not belong to the selected school';
  end if;

  -- Only accept requests when at least one copy is available.
  if tg_op = 'INSERT' and book_available < 1 then
    raise exception 'This book is currently unavailable';
  end if;

  -- Verify the student belongs to the selected school.
  if not exists (
    select 1
    from public.students
    where id = new.student_id
      and school_id = new.school_id
  ) then
    raise exception 'Student does not belong to the selected school';
  end if;

  -- An issued request must reference its actual matching loan.
  if new.status = 'issued' then
    if new.issued_loan_id is null then
      raise exception 'An issued request must reference a Library loan';
    end if;

    if not exists (
      select 1
      from public.library_loans
      where id = new.issued_loan_id
        and school_id = new.school_id
        and book_id = new.book_id
        and student_id = new.student_id
    ) then
      raise exception 'Issued loan does not match the borrowing request';
    end if;
  end if;

  return new;
end;
$$;

drop trigger if exists library_borrow_request_school_check
on public.library_borrow_requests;

create trigger library_borrow_request_school_check
before insert or update
on public.library_borrow_requests
for each row
execute function public.validate_library_borrow_request_school();

-- Match Vidyro's existing server-only database access model.
alter table public.library_borrow_requests enable row level security;

revoke all on public.library_borrow_requests from anon, authenticated;
