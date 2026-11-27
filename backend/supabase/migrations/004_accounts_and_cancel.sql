-- Run after 003_records.sql. Additive and safe to run again.
-- Accounts, workspaces, sessions, applications, journeys, knowledge items, clusters and audit events are
-- JSON documents in the `records` table (kinds: user, workspace, session, application, journey, knowledge,
-- aggregation, cluster_review, integration, audit). Only this status change needs SQL.

alter table runs drop constraint if exists runs_status_check;
alter table runs add constraint runs_status_check
  check (status in ('queued','running','analyzing','done','failed','cancelled'));

-- Speeds up the per-kind listings used by sign-in, audit and knowledge screens.
create index if not exists records_kind_id on records (kind, id);
