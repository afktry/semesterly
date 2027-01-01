begin;
create table if not exists public.semesterly_planners (
    google_subject text primary key,
    revision uuid not null,
    snapshot text not null,
    updated_at timestamptz not null default now()
);
alter table public.semesterly_planners enable row level security;
revoke all on public.semesterly_planners from public, anon, authenticated;
grant select, insert, update on public.semesterly_planners to service_role;
commit;
