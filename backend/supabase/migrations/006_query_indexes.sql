-- Run after 005_cancel_requested.sql. Additive and safe to run again.
-- The API now asks the database for one workspace's, one project's or one person's rows instead of reading a whole
-- table and filtering in Python (see docs/analysis/06-improvements.md, SCL-01 and SCL-03). These indexes serve
-- those queries: JSON containment (sign-in by e-mail, workspace members, invitations), and per-workspace lists.

create index if not exists records_data_gin on records using gin (data jsonb_path_ops);
create index if not exists records_kind_workspace on records (kind, (data ->> 'workspace_id'));

create index if not exists runs_workspace_created on runs ((request ->> 'workspace_id'), created_at desc);
create index if not exists runs_project_created on runs ((request ->> 'project_id'), created_at desc);
