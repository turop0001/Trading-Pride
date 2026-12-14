-- Зеркало JSON-файлов из GitHub (этап 1 переноса на Supabase). Выполнить один раз в Supabase -> SQL Editor.
create table if not exists public.gh_mirror (
  branch text not null default '',
  path text not null,
  data jsonb not null,
  sha text,
  updated_at timestamptz not null default now(),
  primary key (branch, path)
);
alter table public.gh_mirror enable row level security;   -- политик нет: читает и пишет только сервер по service_role
