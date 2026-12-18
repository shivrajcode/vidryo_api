-- =====================================================================
-- 0004 OPERATIONS: transport, reception, library, canteen.
-- Owner: Anuj. All assistant tools on these are READ-ONLY;
-- the rows themselves are written by staff screens / devices.
-- =====================================================================

-- ---------- transport ----------
create table public.transport_routes (
  id              uuid primary key default gen_random_uuid(),
  school_id       uuid not null references public.schools (id) on delete cascade,
  name            text not null,
  vehicle_number  text,
  driver_name     text,
  driver_phone    text,
  is_active       boolean not null default true,
  unique (school_id, name)
);

create table public.route_stops (
  id              uuid primary key default gen_random_uuid(),
  school_id       uuid not null references public.schools (id) on delete cascade,
  route_id        uuid not null references public.transport_routes (id) on delete cascade,
  name            text not null,
  sequence        smallint not null,
  lat             double precision,
  lng             double precision,
  scheduled_time  time,                 -- morning pickup time
  unique (route_id, sequence)
);

create table public.student_transport (
  student_id  uuid primary key references public.students (id) on delete cascade,
  school_id   uuid not null references public.schools (id) on delete cascade,
  route_id    uuid not null references public.transport_routes (id) on delete cascade,
  stop_id     uuid references public.route_stops (id) on delete set null
);
create index student_transport_route_idx on public.student_transport (route_id);

create table public.boarding_events (
  id           uuid primary key default gen_random_uuid(),
  school_id    uuid not null references public.schools (id) on delete cascade,
  student_id   uuid not null references public.students (id) on delete cascade,
  route_id     uuid not null references public.transport_routes (id) on delete cascade,
  stop_id      uuid references public.route_stops (id) on delete set null,
  trip_date    date not null,
  direction    text not null check (direction in ('to_school','to_home')),
  boarded      boolean not null,
  recorded_at  timestamptz not null default now(),
  unique (student_id, trip_date, direction)
);
create index boarding_events_route_date_idx on public.boarding_events (route_id, trip_date);

create table public.bus_locations (
  id           bigint generated always as identity primary key,
  school_id    uuid not null references public.schools (id) on delete cascade,
  route_id     uuid not null references public.transport_routes (id) on delete cascade,
  lat          double precision not null,
  lng          double precision not null,
  speed_kmh    real,
  recorded_at  timestamptz not null default now()
);
create index bus_locations_route_time_idx on public.bus_locations (route_id, recorded_at desc);

-- ---------- reception (pickups) ----------
create table public.authorized_pickups (
  id           uuid primary key default gen_random_uuid(),
  school_id    uuid not null references public.schools (id) on delete cascade,
  student_id   uuid not null references public.students (id) on delete cascade,
  person_name  text not null,
  relation     text not null,
  phone        text,
  id_document  text,                     -- e.g. citizenship no. (masked in UI)
  is_active    boolean not null default true,
  created_at   timestamptz not null default now()
);
create index authorized_pickups_student_idx on public.authorized_pickups (student_id);

create table public.pickup_events (
  id                    uuid primary key default gen_random_uuid(),
  school_id             uuid not null references public.schools (id) on delete cascade,
  student_id            uuid not null references public.students (id) on delete cascade,
  picked_by_name        text not null,
  picked_by_phone       text,
  authorized_pickup_id  uuid references public.authorized_pickups (id) on delete set null,
  is_authorized         boolean not null,
  is_unusual            boolean not null default false,   -- e.g. unusual time / first-time person
  flag_reason           text,
  recorded_by           uuid references public.profiles (id) on delete set null,
  picked_at             timestamptz not null default now()
);
create index pickup_events_school_time_idx on public.pickup_events (school_id, picked_at desc);

-- ---------- library ----------
create table public.library_books (
  id                uuid primary key default gen_random_uuid(),
  school_id         uuid not null references public.schools (id) on delete cascade,
  title             text not null,
  author            text,
  isbn              text,
  category          text,
  language          public.language_code not null default 'en',
  total_copies      integer not null default 1 check (total_copies >= 0),
  available_copies  integer not null default 1 check (available_copies >= 0),
  shelf             text,
  created_at        timestamptz not null default now(),
  check (available_copies <= total_copies)
);
create index library_books_school_idx on public.library_books (school_id);
create index library_books_search_idx on public.library_books
  using gin (to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(author,'') || ' ' || coalesce(category,'')));

create table public.library_loans (
  id           uuid primary key default gen_random_uuid(),
  school_id    uuid not null references public.schools (id) on delete cascade,
  book_id      uuid not null references public.library_books (id) on delete cascade,
  student_id   uuid not null references public.students (id) on delete cascade,
  issued_on    date not null default current_date,
  due_on       date not null,
  returned_on  date
);
create index library_loans_student_idx on public.library_loans (student_id);

-- ---------- canteen ----------
create table public.canteen_items (
  id            uuid primary key default gen_random_uuid(),
  school_id     uuid not null references public.schools (id) on delete cascade,
  name          text not null,
  price         numeric(10,2) not null check (price >= 0),
  allergens     text[] not null default '{}',   -- lower-case, e.g. {'peanut','milk'}
  is_available  boolean not null default true,
  unique (school_id, name)
);

create table public.student_allergies (
  student_id  uuid not null references public.students (id) on delete cascade,
  allergen    text not null,                    -- same vocabulary as canteen_items.allergens
  school_id   uuid not null references public.schools (id) on delete cascade,
  severity    text not null default 'moderate' check (severity in ('mild','moderate','severe')),
  primary key (student_id, allergen)
);

create table public.canteen_orders (
  id                 uuid primary key default gen_random_uuid(),
  school_id          uuid not null references public.schools (id) on delete cascade,
  student_id         uuid not null references public.students (id) on delete cascade,
  item_id            uuid not null references public.canteen_items (id) on delete cascade,
  quantity           integer not null default 1 check (quantity > 0),
  allergen_flag      boolean not null default false,
  flagged_allergens  text[] not null default '{}',
  ordered_at         timestamptz not null default now()
);
create index canteen_orders_student_idx on public.canteen_orders (student_id, ordered_at desc);
