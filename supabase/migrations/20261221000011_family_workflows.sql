-- Optional official calendar inputs. Unknown dates are never assumed to be school days.
create table public.school_attendance_days (
  school_id uuid not null references public.schools(id) on delete cascade,
  day date not null,
  is_school_day boolean not null,
  attendance_cutoff time,
  primary key(school_id,day)
);
alter table public.school_attendance_days enable row level security;
revoke all on public.school_attendance_days from public,anon,authenticated;
grant select,insert,update,delete on public.school_attendance_days to service_role;

alter table public.students add column enrolled_on date, add column withdrawn_on date,
  add check (withdrawn_on >= enrolled_on);
alter table public.notices add column expires_at timestamptz;
create view public.family_published_notices with (security_invoker=true) as
select school_id,class_id,title,body,audience,published_at from public.notices
where published_at<=now() and (expires_at is null or expires_at>now());
revoke all on public.family_published_notices from public,anon,authenticated;
grant select on public.family_published_notices to service_role;

create view public.family_attendance_days with (security_invoker=true) as
select s.id as student_id,s.school_id,d.day,d.is_school_day from public.students s
join public.school_attendance_days d on d.school_id=s.school_id
where s.enrolled_on is not null and d.day>=s.enrolled_on
and (s.withdrawn_on is null or d.day<=s.withdrawn_on);
revoke all on public.family_attendance_days from public,anon,authenticated;
grant select on public.family_attendance_days to service_role;

-- Private drafts. Only the final transition inserts into the shared notices feed.
create table public.notice_drafts (
  id uuid primary key default gen_random_uuid(),
  school_id uuid not null references public.schools,
  created_by uuid not null references public.profiles,
  language text not null default 'auto' check (language in ('auto','en','ne','roman')),
  rejected_by uuid references public.profiles,
  rejected_at timestamptz,
  approved_by uuid references public.profiles,
  class_id uuid references public.classes(id),
  expires_at timestamptz,
  title text not null check (length(trim(title)) between 1 and 200),
  body text not null check (length(trim(body)) between 1 and 3000),
  audience text not null check (audience in ('all','parents','students')),
  status text not null default 'draft' check (status in ('draft','review','approved','published','rejected'))
);
create index notice_drafts_school_author_idx on public.notice_drafts(school_id,created_by);
alter table public.notice_drafts enable row level security;
revoke all on public.notice_drafts from public, anon, authenticated;
grant select,insert,update,delete on public.notice_drafts to service_role;

create function public.guard_notice_draft() returns trigger
language plpgsql set search_path='' as $$
begin
  if tg_op='DELETE' then
    if old.status <> 'draft' then raise exception 'Only drafts can be deleted'; end if;
    return old;
  elsif tg_op='INSERT' then
    if new.status <> 'draft' then raise exception 'New notices must be drafts'; end if;
  elsif not ((old.status='draft' and new.status in ('draft','review'))
          or (old.status='review' and new.status in ('approved','rejected'))
          or (old.status='approved' and new.status='published')) then
    raise exception 'Invalid notice transition';
  elsif (old.school_id,old.created_by) is distinct from (new.school_id,new.created_by)
     or ((old.status,new.status) <> ('draft','draft') and
         (old.title,old.body,old.language,old.audience,old.class_id,old.expires_at) is distinct from
         (new.title,new.body,new.language,new.audience,new.class_id,new.expires_at)) then
    raise exception 'Notice fields are locked';
  end if;
  if not exists (select 1 from public.profiles where id=new.created_by
                 and school_id=new.school_id and role in ('school_admin','teacher')) then
    raise exception 'Invalid school editor';
  end if;
  if new.status in ('approved','published') and not exists (
    select 1 from public.profiles where id=new.approved_by and school_id=new.school_id and role='school_admin'
  ) then raise exception 'School approval required'; end if;
  if new.status='rejected' and (new.rejected_at is null or not exists (
    select 1 from public.profiles where id=new.rejected_by and school_id=new.school_id and role='school_admin'
  )) then raise exception 'School review required'; end if;
  if new.class_id is not null and not exists (
    select 1 from public.classes where id=new.class_id and school_id=new.school_id
  ) then raise exception 'Invalid school class'; end if;
  return new;
end $$;
create trigger guard_notice_draft before insert or update or delete on public.notice_drafts
for each row execute function public.guard_notice_draft();

create function public.publish_reviewed_notice() returns trigger
language plpgsql set search_path='' as $$
begin
  if new.status='published' and old.status='approved' then
    insert into public.notices(school_id,title,body,audience,created_by,expires_at,class_id)
    values(new.school_id,new.title,new.body,new.audience,new.created_by,new.expires_at,new.class_id);
  end if;
  return new;
end $$;
create trigger publish_notice after update of status on public.notice_drafts
for each row execute function public.publish_reviewed_notice();

-- Kept private and deliberately not invoked by generate_family_alerts until
-- enrollment history and an authoritative school calendar are maintained.
create function public.generate_missing_register_alerts(target_school uuid, local_now timestamp)
returns integer language sql set search_path='' as $$
with missing as (
  select s.school_id,s.class_id,count(*) as missing_count
  from public.students s
  join public.school_attendance_days d on d.school_id=s.school_id and d.day=local_now::date
  where s.school_id=target_school and s.class_id is not null and s.is_active
    and s.enrolled_on<=d.day and (s.withdrawn_on is null or s.withdrawn_on>=d.day)
    and d.is_school_day and local_now::time>=d.attendance_cutoff
    and not exists(select 1 from public.attendance_records a where a.school_id=s.school_id
                   and a.student_id=s.id and a.date=d.day)
  group by s.school_id,s.class_id
), inserted as (
  insert into public.notifications(school_id,recipient_profile_id,class_id,type,title,body,dedupe_key,status,sent_at)
  select m.school_id,p.id,c.id,'attendance_not_marked','Attendance not marked',
         c.name || ': ' || m.missing_count || ' missing attendance records on ' || local_now::date,
         concat_ws(':','attendance_not_marked',m.school_id,c.id,local_now::date,p.id),'sent',now()
  from missing m join public.classes c on c.id=m.class_id and c.school_id=m.school_id
  join public.staff_members t on t.id=c.class_teacher_id and t.school_id=m.school_id and t.is_active
  join public.profiles p on p.id=t.profile_id and p.school_id=m.school_id and p.role='teacher'
  on conflict(school_id,dedupe_key) do nothing returning 1
) select count(*)::integer from inserted
$$;
revoke all on function public.generate_missing_register_alerts(uuid,timestamp)
  from public,anon,authenticated,service_role;

-- Called by the school admin rule run. Repeated/concurrent runs share the same keys.
create function public.generate_family_alerts(target_school uuid) returns integer
language sql set search_path='' as $$
with clock as (select now() at time zone 'Asia/Kathmandu' as local_now),
events as (
  select a.student_id, 'student_absent' as kind, a.date::text as event_key,
         'Marked absent on ' || a.date as message
  from public.attendance_records a, clock
  where a.school_id=target_school and a.status='absent'
    and a.date between local_now::date-6 and local_now::date
  union all
  select f.student_id,'fee_due',f.id::text || case when due_date<local_now::date then ':overdue' else ':upcoming' end,
         f.title || ' — payment due ' || due_date
  from public.fee_invoices f, clock where f.school_id=target_school and f.status in ('unpaid','partial')
    and due_date<=local_now::date+7 and f.amount > coalesce((select sum(p.amount) from public.fee_payments p
        where p.school_id=target_school and p.invoice_id=f.id),0)
), inserted as (
 insert into public.notifications(school_id,recipient_profile_id,student_id,class_id,type,title,body,dedupe_key,status,sent_at)
 select target_school,p.id,s.id,s.class_id,e.kind::public.notification_type,replace(e.kind,'_',' '),
        s.full_name || ': ' || e.message, concat_ws(':',e.kind,s.id,e.event_key,p.id),'sent',now()
 from events e join public.students s on s.id=e.student_id and s.school_id=target_school and s.is_active
 join public.profiles p on p.school_id=target_school and
   ((p.role='student' and p.id=s.profile_id) or (p.role='parent' and exists
   (select 1 from public.parent_students l where l.school_id=target_school and l.student_id=s.id and l.parent_profile_id=p.id)))
 on conflict(school_id,dedupe_key) do nothing returning 1
) select count(*)::integer from inserted
$$;
revoke all on function public.generate_family_alerts(uuid) from public,anon,authenticated;
grant execute on function public.generate_family_alerts(uuid) to service_role;
insert into public.ai_tools(key,name,module,description,default_route)
values ('notice_wording','Notice drafting','assistant','Draft wording for human review','ai');
insert into public.ai_role_permissions(role,tool_key,allowed)
values ('teacher','notice_wording',true),('school_admin','notice_wording',true);
