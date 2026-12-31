-- Team events: tracks, prizes, rules, winners, and teams on a registration.

alter table events add column if not exists team_min integer not null default 1;
alter table events add column if not exists team_max integer not null default 1;
alter table events add column if not exists tracks jsonb not null default '[]';
alter table events add column if not exists prizes jsonb not null default '[]';
alter table events add column if not exists rules text not null default '';
alter table events add column if not exists winners jsonb not null default '[]';
alter table events drop constraint if exists events_team_size;
alter table events add constraint events_team_size check (team_min >= 1 and team_max >= team_min);

alter table registrations add column if not exists team_name text not null default '';
alter table registrations add column if not exists teammates jsonb not null default '[]';
alter table registrations add column if not exists track text not null default '';
alter table registrations add column if not exists needs_team boolean not null default false;
