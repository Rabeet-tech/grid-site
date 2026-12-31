-- The full application form, a reference code for tracking, and notes for reviewers.

alter table applications add column if not exists reference text;
alter table applications add column if not exists reg_no text not null default '';
alter table applications add column if not exists phone text not null default '';
alter table applications add column if not exists year text not null default '';
alter table applications add column if not exists teams jsonb not null default '[]';
alter table applications add column if not exists skills text not null default '';
alter table applications add column if not exists why text not null default '';
alter table applications add column if not exists link text not null default '';
alter table applications add column if not exists notes text not null default '';
alter table applications add column if not exists reviewed_by text not null default '';

update applications
set reference = 'GRID-' || upper(substr(md5(random()::text || id::text), 1, 4)) || '-' || upper(substr(md5(id::text || random()::text), 1, 4))
where reference is null;
alter table applications alter column reference set not null;
create unique index if not exists applications_reference on applications (reference);

alter table applications drop constraint if exists applications_status_check;
alter table applications add constraint applications_status_check
  check (status in ('new', 'interview', 'accepted', 'waitlist', 'rejected'));
