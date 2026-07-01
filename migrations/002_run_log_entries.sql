-- Migration: per-run application log entries
-- Safe to run multiple times (idempotent)

create table if not exists run_log_entries (
  id         uuid primary key default gen_random_uuid(),
  run_id     uuid not null references run_logs(id) on delete cascade,
  logged_at  timestamptz not null,
  level      text not null,   -- 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'CRITICAL'
  message    text not null,
  created_at timestamptz default now()
);

create index if not exists run_log_entries_run_id_idx  on run_log_entries (run_id);
create index if not exists run_log_entries_logged_at_idx on run_log_entries (logged_at desc);
