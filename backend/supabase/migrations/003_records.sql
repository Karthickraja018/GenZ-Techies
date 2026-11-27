-- JSON documents grouped by kind (projects). Run after schema.sql. Additive and safe to run again.

create table if not exists records (
  kind       text not null,
  id         text not null,
  data       jsonb not null,
  created_at double precision not null,
  primary key (kind, id)
);
create index if not exists records_kind_created on records (kind, created_at);

-- Row-level security with no policies: only the backend's secret / service_role key can use the table.
alter table records enable row level security;
