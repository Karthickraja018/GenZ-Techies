-- Run after 004_accounts_and_cancel.sql. Additive and safe to run again.
-- Cancelling a run sets this flag; without the column the request fails with "storage is unavailable".

alter table runs add column if not exists cancel_requested boolean not null default false;

notify pgrst, 'reload schema';
