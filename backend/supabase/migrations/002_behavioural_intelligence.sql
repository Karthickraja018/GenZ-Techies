-- Behavioural Intelligence Engine. Run AFTER ../schema.sql, in the Supabase SQL editor.
-- Additive only (no existing table is altered or dropped) and safe to run again.

begin;

create table if not exists digital_twins (
  id              text primary key,
  current_version integer not null check (current_version >= 1),
  data            jsonb not null,
  created_at      double precision not null,
  updated_at      double precision not null
);

create table if not exists twin_versions (
  twin_id    text not null references digital_twins (id),
  version    integer not null check (version >= 1),
  data       jsonb not null,
  created_at double precision not null,
  primary key (twin_id, version)               -- no duplicate versions
);

create table if not exists behaviour_observations (
  id                text primary key,
  twin_id           text not null references digital_twins (id),
  run_id            text references runs (id) on delete set null,  -- reviewed knowledge outlives its run
  observation_type  text not null,
  validation_status text not null check (validation_status in ('pending','accepted','rejected')),
  data              jsonb not null,
  created_at        double precision not null
);
create index if not exists observations_twin on behaviour_observations (twin_id, validation_status, created_at desc);
create index if not exists observations_run on behaviour_observations (run_id);

create table if not exists twin_metrics (
  twin_id    text not null references digital_twins (id),
  run_id     text not null references runs (id) on delete cascade,
  data       jsonb not null,
  created_at double precision not null,
  primary key (twin_id, run_id)
);

create table if not exists twin_proposals (
  id      text primary key,
  twin_id text not null references digital_twins (id),
  status  text not null check (status in ('approved','rejected')),
  data    jsonb not null
);
create index if not exists proposals_twin on twin_proposals (twin_id);

-- Versions are history: nothing may change or remove them.
create or replace function reject_version_change() returns trigger language plpgsql as $$
begin
  raise exception 'twin_versions rows are immutable';
end $$;
drop trigger if exists twin_versions_immutable on twin_versions;
create trigger twin_versions_immutable before update or delete on twin_versions
  for each row execute function reject_version_change();

-- Twin plus version 1, in one transaction.
create or replace function create_twin(p_twin jsonb, p_version jsonb)
returns boolean language plpgsql as $$
begin
  insert into digital_twins (id, current_version, data, created_at, updated_at)
  values (p_twin->>'id', 1, p_twin, (p_twin->>'created_at')::float8, (p_twin->>'updated_at')::float8)
  on conflict (id) do nothing;
  if not found then
    return false;
  end if;
  insert into twin_versions (twin_id, version, data, created_at)
  values (p_twin->>'id', 1, p_version, (p_version->>'created_at')::float8);
  return true;
end $$;

-- Append a version only if nobody else did first.
create or replace function add_twin_version(p_twin_id text, p_expected integer, p_version jsonb)
returns boolean language plpgsql as $$
begin
  if (p_version->>'version')::int <> p_expected + 1 then
    return false;
  end if;
  update digital_twins
     set current_version = p_expected + 1,
         updated_at = (p_version->>'created_at')::float8,
         data = data || jsonb_build_object('current_version', p_expected + 1,
                                           'profile', p_version->'profile',
                                           'updated_at', p_version->'created_at')
   where id = p_twin_id and current_version = p_expected;   -- row lock serialises writers
  if not found then
    return false;
  end if;
  insert into twin_versions (twin_id, version, data, created_at)
  values (p_twin_id, p_expected + 1, p_version, (p_version->>'created_at')::float8);
  return true;
end $$;

alter table digital_twins          enable row level security;
alter table twin_versions          enable row level security;
alter table behaviour_observations enable row level security;
alter table twin_metrics           enable row level security;
alter table twin_proposals         enable row level security;

revoke execute on function create_twin(jsonb, jsonb) from public, anon, authenticated;
revoke execute on function add_twin_version(text, integer, jsonb) from public, anon, authenticated;
grant execute on function create_twin(jsonb, jsonb) to service_role;
grant execute on function add_twin_version(text, integer, jsonb) to service_role;

commit;
