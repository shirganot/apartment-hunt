-- Add structured context column to run_log_entries for key/value log fields
alter table run_log_entries
  add column if not exists context jsonb;
