-- Run once in Supabase SQL editor for project "vidyro"
-- https://supabase.com/dashboard/project/uyneqeqaerepffmnfizh/sql/new
-- Week 2 Finance & HR Draft Helper (Rojesh)

create table if not exists ai_request_logs (
  id bigserial primary key,
  trace_id text not null,
  school_id text not null,
  role text not null,
  feature text,
  user_message text,
  model text,
  tools_called jsonb default '[]'::jsonb,
  latency_ms integer default 0,
  input_tokens integer default 0,
  output_tokens integer default 0,
  cost_usd numeric(12, 6) default 0,
  result text,
  created_at timestamptz default now()
);

create table if not exists ai_drafts (
  id text primary key,
  school_id text not null,
  draft_type text not null,
  asked_by text not null,
  status text not null default 'waiting',
  payload jsonb not null default '{}'::jsonb,
  decided_by text,
  note text default '',
  posted boolean default false,
  sent boolean default false,
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

alter table ai_request_logs enable row level security;
alter table ai_drafts enable row level security;

drop policy if exists "no anon read logs" on ai_request_logs;
drop policy if exists "no anon write logs" on ai_request_logs;
drop policy if exists "no anon read drafts" on ai_drafts;
drop policy if exists "no anon write drafts" on ai_drafts;

-- Backend uses SUPABASE_SECRET_KEY (bypasses RLS).
-- Anon/publishable cannot read or write these tables from the browser.
create policy "no anon read logs" on ai_request_logs
  for select to anon using (false);

create policy "no anon write logs" on ai_request_logs
  for insert to anon with check (false);

create policy "no anon read drafts" on ai_drafts
  for select to anon using (false);

create policy "no anon write drafts" on ai_drafts
  for all to anon using (false) with check (false);

grant usage on schema public to anon, authenticated, service_role;
grant all on table ai_request_logs to service_role;
grant all on table ai_drafts to service_role;
grant usage, select on all sequences in schema public to service_role;
