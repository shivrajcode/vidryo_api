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

alter table public.students add column enrolled_on date, add column withdrawn_on date;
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
  approved_by uuid references public.profiles,
  class_id uuid references public.classes(id),
  expires_at timestamptz,
  title text not null,
  body text not null,
  audience text not null check (audience in ('all','parents','students')),
  status text not null default 'draft' check (status in ('draft','review','approved','published'))
);
alter table public.notice_drafts enable row level security;
revoke all on public.notice_drafts from public, anon, authenticated;
grant select,insert,update on public.notice_drafts to service_role;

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
  select s.id,'attendance_not_marked',local_now::date::text,
         'Attendance has not been marked for ' || local_now::date
  from public.students s, clock where s.school_id=target_school and s.class_id is not null
    and s.enrolled_on <= local_now::date and (s.withdrawn_on is null or s.withdrawn_on >= local_now::date)
    and exists(select 1 from public.school_attendance_days d where d.school_id=target_school
               and d.day=local_now::date and d.is_school_day and local_now::time >= d.attendance_cutoff)
    and not exists(select 1 from public.attendance_records a where a.school_id=target_school
                   and a.student_id=s.id and a.date=local_now::date)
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
   ((e.kind='attendance_not_marked' and p.role='teacher' and exists (select 1 from public.classes c join public.staff_members t on t.id=c.class_teacher_id where c.school_id=target_school and t.school_id=target_school and t.is_active and c.id=s.class_id and t.profile_id=p.id)) or (e.kind<>'attendance_not_marked' and p.role='student' and p.id=s.profile_id) or (e.kind<>'attendance_not_marked' and p.role='parent' and exists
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
