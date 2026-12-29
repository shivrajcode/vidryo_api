
-- =====================================================================
-- SQL Title: Secure Transport GPS Devices and Driver Assignments
-- Migration: 20261223000013
--
-- Purpose:
--   1. Register dedicated GPS trackers and driver smartphones.
--   2. Link trackers permanently to buses/routes.
--   3. Register driver phones to Transport staff members.
--   4. Allow administrator-controlled, time-limited assignments.
--   5. Prevent overlapping assignments.
--   6. Validate every new GPS location against its device and assignment.
--   7. Preserve school isolation and existing location history.
--
-- IMPORTANT:
--   Run this migration only after reviewing the complete SQL.
-- =====================================================================


-- ============================================================
-- 1. Required indexes for school-scoped foreign keys
-- ============================================================

create unique index if not exists transport_routes_id_school_uidx
    on public.transport_routes(id, school_id);

create unique index if not exists staff_members_id_school_uidx
    on public.staff_members(id, school_id);


-- ============================================================
-- 2. Register GPS devices
-- ============================================================

create table public.bus_tracking_devices (
    id uuid primary key default gen_random_uuid(),

    school_id uuid not null
        references public.schools(id) on delete cascade,

    device_type text not null
        check (device_type in ('gps_tracker', 'driver_phone')),

    device_name text not null
        check (length(trim(device_name)) > 0),

    -- Dedicated tracker: permanently assigned to a route/bus.
    route_id uuid,

    -- Driver phone: registered to a Transport staff member.
    staff_member_id uuid,

    -- Store SHA-256 hex digest only, never plaintext credentials.
    token_hash text not null unique
        check (token_hash ~ '^[0-9a-f]{64}$'),

    is_active boolean not null default true,

    last_seen_at timestamptz,

    created_at timestamptz not null default now(),

    updated_at timestamptz not null default now(),

    constraint bus_tracking_device_owner_check check (
        (
            device_type = 'gps_tracker'
            and route_id is not null
            and staff_member_id is null
        )
        or
        (
            device_type = 'driver_phone'
            and route_id is null
            and staff_member_id is not null
        )
    ),

    constraint bus_tracking_device_route_school_fk
        foreign key (route_id, school_id)
        references public.transport_routes(id, school_id)
        on delete restrict,

    constraint bus_tracking_device_staff_school_fk
        foreign key (staff_member_id, school_id)
        references public.staff_members(id, school_id)
        on delete restrict,

    constraint bus_tracking_device_id_school_unique
        unique (id, school_id)
);


-- Only one active dedicated tracker per bus.
create unique index bus_tracking_one_active_tracker_per_route
    on public.bus_tracking_devices(route_id)
    where device_type = 'gps_tracker' and is_active = true;

-- A driver can have one active registered phone.
-- An old inactive phone can remain in the audit history.
create unique index bus_tracking_one_active_phone_per_staff
    on public.bus_tracking_devices(staff_member_id)
    where device_type = 'driver_phone' and is_active = true;

create index bus_tracking_devices_school_idx
    on public.bus_tracking_devices(school_id, device_type, is_active);


-- ============================================================
-- 3. Validate device registration
-- ============================================================

create or replace function public.validate_bus_tracking_device()
returns trigger
language plpgsql
set search_path = public
as $$
declare
    v_active boolean;
    v_department text;
begin
    -- Device identity and ownership cannot be changed after registration.
    -- Other fields, such as is_active and token_hash, may be updated.
    if TG_OP = 'UPDATE' then

        if NEW.id is distinct from OLD.id
           or NEW.school_id is distinct from OLD.school_id
           or NEW.device_type is distinct from OLD.device_type
           or NEW.route_id is distinct from OLD.route_id
           or NEW.staff_member_id is distinct from OLD.staff_member_id
           or NEW.created_at is distinct from OLD.created_at
        then
            raise exception 'Device identity and ownership cannot be changed after registration';
        end if;

        -- Never allow an active device linked to inactive resources.
        if NEW.is_active is true then

            if NEW.device_type = 'gps_tracker' then

                select is_active
                into v_active
                from public.transport_routes
                where id = NEW.route_id
                  and school_id = NEW.school_id;

                if not found or v_active is not true then
                    raise exception 'Cannot activate tracker for an inactive or missing route';
                end if;

            elsif NEW.device_type = 'driver_phone' then

                select is_active, department
                into v_active, v_department
                from public.staff_members
                where id = NEW.staff_member_id
                  and school_id = NEW.school_id;

                if not found
                   or v_active is not true
                   or lower(trim(coalesce(v_department, ''))) <> 'transport' then
                    raise exception 'Cannot activate phone for inactive or non-Transport staff';
                end if;

            end if;
        end if;

        return NEW;
    end if;

    if NEW.device_type = 'gps_tracker' then

        select is_active
        into v_active
        from public.transport_routes
        where id = NEW.route_id
          and school_id = NEW.school_id;

        if not found or v_active is not true then
            raise exception 'GPS tracker must belong to an active route in the same school';
        end if;

    elsif NEW.device_type = 'driver_phone' then

        select is_active, department
        into v_active, v_department
        from public.staff_members
        where id = NEW.staff_member_id
          and school_id = NEW.school_id;

        if not found or v_active is not true then
            raise exception 'Driver phone must belong to active staff in the same school';
        end if;

        if lower(trim(coalesce(v_department, ''))) <> 'transport' then
            raise exception 'Driver phone must belong to Transport department staff';
        end if;

    end if;

    return NEW;
end;
$$;

create trigger bus_tracking_device_validate
before insert or update on public.bus_tracking_devices
for each row
execute function public.validate_bus_tracking_device();


-- ============================================================
-- 4. Time-limited driver-to-bus assignments
-- ============================================================

create table public.bus_driver_assignments (
    id uuid primary key default gen_random_uuid(),

    school_id uuid not null
        references public.schools(id) on delete cascade,

    route_id uuid not null,

    staff_member_id uuid not null,

    device_id uuid not null,

    starts_at timestamptz not null,

    ends_at timestamptz,

    -- Authenticated administrator who created the assignment.
    created_by uuid not null
        references public.profiles(id) on delete restrict,

    -- Administrator who manually ended the assignment, if applicable.
    ended_by uuid
        references public.profiles(id) on delete restrict,

    created_at timestamptz not null default now(),

    constraint bus_driver_assignment_time_check
        check (ends_at is null or ends_at > starts_at),

    constraint bus_driver_assignment_ended_by_check
        check (ended_by is null or ends_at is not null),

    constraint bus_driver_assignment_route_school_fk
        foreign key (route_id, school_id)
        references public.transport_routes(id, school_id)
        on delete restrict,

    constraint bus_driver_assignment_staff_school_fk
        foreign key (staff_member_id, school_id)
        references public.staff_members(id, school_id)
        on delete restrict,

    constraint bus_driver_assignment_device_school_fk
        foreign key (device_id, school_id)
        references public.bus_tracking_devices(id, school_id)
        on delete restrict
);


-- ============================================================
-- 5. Prevent overlapping assignments
-- ============================================================

-- PostgreSQL GiST support for UUID equality + time-range overlap.
create extension if not exists btree_gist with schema extensions;

-- Assignments use [starts_at, ends_at):
-- the ending instant is excluded, allowing back-to-back duties.

alter table public.bus_driver_assignments
    add constraint bus_device_no_overlapping_assignments
    exclude using gist (
        school_id with =,
        device_id with =,
        tstzrange(
            starts_at,
            coalesce(ends_at, 'infinity'::timestamptz),
            '[)'
        ) with &&
    );

-- A driver cannot be assigned to two buses at overlapping times.
alter table public.bus_driver_assignments
    add constraint bus_driver_no_overlapping_assignments
    exclude using gist (
        school_id with =,
        staff_member_id with =,
        tstzrange(
            starts_at,
            coalesce(ends_at, 'infinity'::timestamptz),
            '[)'
        ) with &&
    );

alter table public.bus_driver_assignments
    add constraint bus_route_no_overlapping_assignments
    exclude using gist (
        school_id with =,
        route_id with =,
        tstzrange(
            starts_at,
            coalesce(ends_at, 'infinity'::timestamptz),
            '[)'
        ) with &&
    );

create index bus_driver_assignments_school_route_idx
    on public.bus_driver_assignments(school_id, route_id, starts_at desc);

create index bus_driver_assignments_staff_idx
    on public.bus_driver_assignments(school_id, staff_member_id);


-- ============================================================
-- 6. Validate administrator-created assignments
-- ============================================================

create or replace function public.validate_bus_driver_assignment()
returns trigger
language plpgsql
set search_path = public
as $$
declare
    v_device_type text;
    v_device_staff_id uuid;
    v_device_active boolean;
    v_staff_active boolean;
    v_department text;
    v_route_active boolean;
begin
    -- Assignment identity is immutable after creation.
    -- Only ends_at and ended_by may change when closing an assignment.
    if TG_OP = 'UPDATE' then

        if NEW.id is distinct from OLD.id
           or NEW.school_id is distinct from OLD.school_id
           or NEW.route_id is distinct from OLD.route_id
           or NEW.staff_member_id is distinct from OLD.staff_member_id
           or NEW.device_id is distinct from OLD.device_id
           or NEW.starts_at is distinct from OLD.starts_at
           or NEW.created_by is distinct from OLD.created_by
           or NEW.created_at is distinct from OLD.created_at
        then
            raise exception 'Assignment identity cannot be changed after creation';
        end if;
        -- An assignment can be closed only once, never reopened.
        if OLD.ends_at is not null then
            raise exception 'A closed driver assignment cannot be changed or reopened';
        end if;

        if NEW.ends_at is null then
            raise exception 'An assignment update must close the assignment';
        end if;

        if NEW.ended_by is null then
            raise exception 'Closing an assignment requires the administrator profile ID';
        end if;

        return NEW;
    end if;

    select device_type, staff_member_id, is_active
    into v_device_type, v_device_staff_id, v_device_active
    from public.bus_tracking_devices
    where id = NEW.device_id
      and school_id = NEW.school_id;

    if not found
       or v_device_type <> 'driver_phone'
       or v_device_active is not true then
        raise exception 'Assignment requires an active driver phone registered in this school';
    end if;

    if v_device_staff_id is distinct from NEW.staff_member_id then
        raise exception 'Driver phone does not belong to the assigned staff member';
    end if;

    select is_active, department
    into v_staff_active, v_department
    from public.staff_members
    where id = NEW.staff_member_id
      and school_id = NEW.school_id;

    if not found
       or v_staff_active is not true
       or lower(trim(coalesce(v_department, ''))) <> 'transport' then
        raise exception 'Assigned driver must be active Transport department staff';
    end if;

    select is_active
    into v_route_active
    from public.transport_routes
    where id = NEW.route_id
      and school_id = NEW.school_id;

    if not found or v_route_active is not true then
        raise exception 'Assignment requires an active route in the same school';
    end if;

    return NEW;
end;
$$;

create trigger bus_driver_assignment_validate
before insert or update on public.bus_driver_assignments
for each row
execute function public.validate_bus_driver_assignment();


-- ============================================================
-- 7. Attribute GPS locations to registered devices
-- ============================================================

alter table public.bus_locations
    add column device_id uuid;

alter table public.bus_locations
    add constraint bus_locations_device_school_fk
    foreign key (device_id, school_id)
    references public.bus_tracking_devices(id, school_id)
    on delete restrict;

-- Prevent route deletion from cascading into GPS history.
alter table public.bus_locations
    drop constraint bus_locations_route_id_fkey;

alter table public.bus_locations
    add constraint bus_locations_route_id_fkey
    foreign key (route_id)
    references public.transport_routes(id)
    on delete restrict;

-- Prevent school deletion from cascading into GPS history.
alter table public.bus_locations
    drop constraint bus_locations_school_id_fkey;

alter table public.bus_locations
    add constraint bus_locations_school_id_fkey
    foreign key (school_id)
    references public.schools(id)
    on delete restrict;
-- All existing GPS rows must have a device ID before this
-- constraint is validated. The table was verified empty.
alter table public.bus_locations
    add constraint bus_locations_require_device
    check (device_id is not null) not valid;

alter table public.bus_locations
    validate constraint bus_locations_require_device;

create index bus_locations_device_time_idx
    on public.bus_locations(device_id, recorded_at desc);


-- ============================================================
-- 8. Enforce GPS device and assignment authorization
-- ============================================================

create or replace function public.validate_bus_location_device()
returns trigger
language plpgsql
set search_path = public
as $$
declare
    v_device_type text;
    v_device_route_id uuid;
    v_device_active boolean;
    v_recorded_at timestamptz;
    v_route_active boolean;
begin
    -- GPS history is append-only; existing records cannot be changed.
    if TG_OP = 'UPDATE' then
        raise exception 'GPS location history cannot be modified';
    end if;

    if NEW.device_id is null then
        raise exception 'GPS location must identify its submitting device';
    end if;

v_recorded_at := coalesce(NEW.recorded_at, now());

    -- Validate geographic coordinates.
    if NEW.lat < -90 or NEW.lat > 90 then
        raise exception 'GPS latitude must be between -90 and 90';
    end if;

    if NEW.lng < -180 or NEW.lng > 180 then
        raise exception 'GPS longitude must be between -180 and 180';
    end if;

    -- Speed cannot be negative or exceed a reasonable vehicle speed.
    if NEW.speed_kmh is not null
       and (NEW.speed_kmh < 0 or NEW.speed_kmh > 200) then
        raise exception 'GPS speed must be between 0 and 200 km/h';
    end if;

    -- Reject timestamps too far in the future or too old.
    if v_recorded_at > now() + interval '2 minutes' then
        raise exception 'GPS location timestamp cannot be in the future';
    end if;

    if v_recorded_at < now() - interval '5 minutes' then
        raise exception 'GPS location is too old to accept';
    end if;
    select device_type, route_id, is_active
    into v_device_type, v_device_route_id, v_device_active
    from public.bus_tracking_devices
    where id = NEW.device_id
      and school_id = NEW.school_id;

    if not found or v_device_active is not true then
        raise exception 'GPS device is not registered or active in this school';
    end if;

    select is_active
    into v_route_active
    from public.transport_routes
    where id = NEW.route_id
      and school_id = NEW.school_id;

    if not found or v_route_active is not true then
        raise exception 'GPS location route is not active in this school';
    end if;

    if v_device_type = 'gps_tracker' then

        if v_device_route_id is distinct from NEW.route_id then
            raise exception 'Dedicated tracker cannot submit locations for another bus';
        end if;

    elsif v_device_type = 'driver_phone' then

        if not exists (
            select 1
            from public.bus_driver_assignments a
            join public.staff_members s
              on s.id = a.staff_member_id
             and s.school_id = a.school_id
            where a.device_id = NEW.device_id
              and a.school_id = NEW.school_id
              and a.route_id = NEW.route_id
              and a.starts_at <= v_recorded_at
              and (
                  a.ends_at is null
                  or a.ends_at > v_recorded_at
              )
              and s.is_active is true
              and lower(trim(coalesce(s.department, ''))) = 'transport'
        ) then
            raise exception 'Driver phone requires an active assignment to active Transport staff for this bus';
        end if;

    else
        raise exception 'Unsupported GPS device type';
    end if;

    -- Update last-seen time only after authorization succeeds.
    update public.bus_tracking_devices
    set last_seen_at = greatest(
        coalesce(last_seen_at, v_recorded_at),
        v_recorded_at
    )
    where id = NEW.device_id
      and school_id = NEW.school_id;

    return NEW;
end;
$$;

create trigger bus_location_validate_device
before insert or update on public.bus_locations
for each row
execute function public.validate_bus_location_device();

create or replace function public.prevent_bus_location_delete()
returns trigger
language plpgsql
set search_path = public
as $$
begin
    raise exception
        'GPS location history cannot be deleted; archive the route or school instead';
end;
$$;

drop trigger if exists bus_location_prevent_delete
    on public.bus_locations;

create trigger bus_location_prevent_delete
before delete on public.bus_locations
for each row
execute function public.prevent_bus_location_delete();

-- ============================================================
-- 9. Database access security
-- ============================================================

alter table public.bus_tracking_devices enable row level security;
alter table public.bus_driver_assignments enable row level security;

revoke all on public.bus_tracking_devices from anon, authenticated;
revoke all on public.bus_driver_assignments from anon, authenticated;
revoke all on public.bus_locations from anon, authenticated;


-- =====================================================================
-- END OF MIGRATION
-- =====================================================================
