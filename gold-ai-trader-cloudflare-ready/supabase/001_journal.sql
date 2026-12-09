-- Run in Supabase: SQL Editor > New query > paste > Run.
-- NOT used by the current dashboard yet. Prepared for the journal/login phase.
create table if not exists public.journal_entries (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
  created_at timestamptz not null default now(),
  signal_id text,
  symbol text not null,
  side text not null check (side in ('BUY','SELL')),
  executed boolean not null default false,      -- copied is NOT the same as traded
  entry numeric, stop_loss numeric, take_profit numeric, volume numeric,
  risk_pct numeric, result_r numeric, profit_loss numeric,
  mode text not null default 'DEMO' check (mode in ('DEMO','PAPER','LIVE')),
  discipline_rating int check (discipline_rating between 1 and 5),
  notes text
);
alter table public.journal_entries enable row level security;
create policy "own rows read"   on public.journal_entries for select using (auth.uid() = user_id);
create policy "own rows insert" on public.journal_entries for insert with check (auth.uid() = user_id);
create policy "own rows update" on public.journal_entries for update using (auth.uid() = user_id);
create policy "own rows delete" on public.journal_entries for delete using (auth.uid() = user_id);
