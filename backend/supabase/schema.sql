-- PersonaPilot schema. Paste into the Supabase SQL editor and run. Safe to run again.
-- Times are Unix epoch seconds so local and Supabase stores return the same shapes.

create table if not exists runs (
  id            text primary key,
  status        text not null check (status in ('queued','running','analyzing','done','failed')),
  request       jsonb not null,
  summary       jsonb not null default '[]'::jsonb,
  finding_count integer,
  error         text,
  created_at    double precision not null,
  claimed_by    text,
  heartbeat_at  double precision,
  finished_at   double precision
);
create index if not exists runs_status_created on runs (status, created_at);

create table if not exists persona_runs (
  run_id     text not null references runs (id) on delete cascade,
  persona_id text not null,
  data       jsonb not null,
  primary key (run_id, persona_id)
);

create table if not exists steps (
  run_id     text not null references runs (id) on delete cascade,
  persona_id text not null,
  step       integer not null,
  data       jsonb not null,
  primary key (run_id, persona_id, step)
);

create table if not exists reports (
  run_id text primary key references runs (id) on delete cascade,
  data   jsonb not null
);

create table if not exists reviews (
  run_id     text not null references runs (id) on delete cascade,
  finding_id text not null,
  data       jsonb not null,
  primary key (run_id, finding_id)
);

-- Row-level security with no policies: the public (anon) key can read and write nothing.
-- The backend uses the secret / service_role key, which bypasses RLS.
alter table runs         enable row level security;
alter table persona_runs enable row level security;
alter table steps        enable row level security;
alter table reports      enable row level security;
alter table reviews      enable row level security;

-- Queue: hand the oldest queued run to exactly one worker.
create or replace function claim_run(worker text)
returns setof runs
language sql
as $$
  update runs
     set status = 'running', claimed_by = worker, heartbeat_at = extract(epoch from now())
   where id = (select id from runs where status = 'queued'
               order by created_at for update skip locked limit 1)
  returning *;
$$;
revoke execute on function claim_run(text) from public, anon, authenticated;
grant execute on function claim_run(text) to service_role;

-- Private bucket: screenshots are served through the API.
insert into storage.buckets (id, name, public)
values ('screenshots', 'screenshots', false)
on conflict (id) do nothing;
