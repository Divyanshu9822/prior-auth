-- The administrator sets up the connection to the EHR, tests it, and sees how the last look at it went.

alter table job drop constraint job_kind_check, drop constraint job_check;
alter table job
  add constraint job_kind_check check (kind in ('read_document', 'find_orders', 'fetch_record', 'find_proof', 'build_package', 'check_policy', 'suggest_changes', 'test_ehr')),
  add constraint job_check check (clinic_id is not null and (kind in ('check_policy', 'suggest_changes', 'find_orders', 'test_ehr') or patient_id is not null)),
  -- How it went, in one word. Never what the EHR sent.
  add column outcome text check (outcome in ('all', 'part', 'none', 'connected', 'answered', 'simulated', 'no_answer', 'sign_in_failed', 'no_access', 'not_fhir', 'read_failed', 'settings_wrong', 'not_allowed'));
create index on job (clinic_id, kind, ended_at) where kind in ('find_orders', 'test_ehr');

grant update (outcome) on job to app_worker, app_reader;

-- Administrators see only these two kinds of work, which never point to a patient.
create policy administrator_read on job for select to app_api
  using (clinic_id = (select my_clinic()) and kind in ('find_orders', 'test_ehr') and patient_id is null and request_id is null and (select i_am('administrator')));
create policy administrator_add on job for insert to app_api
  with check (clinic_id = (select my_clinic()) and kind = 'test_ehr' and patient_id is null and request_id is null and (select i_am('administrator')));
alter policy staff_add on job with check (clinic_id = (select my_clinic()) and kind <> 'test_ehr' and (select i_am('specialist')));

-- The key the app signs in to the EHR with. The private half is sealed, and the API cannot read it back.
create table ehr_key (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null references clinic,
  public_key jsonb not null,
  sealed bytea not null,
  key_name text not null,
  created_by uuid not null,
  created_at timestamptz not null default now(),
  unique (id, clinic_id),
  foreign key (created_by, clinic_id) references app_user (id, clinic_id)
);
create index on ehr_key (clinic_id, created_at desc);

-- Every connection that was tried. The settings of one never change. New settings are a new row.
create table ehr_connection (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null references clinic,
  kind text not null check (kind in ('oracle', 'standard')),
  url text not null check (url ~ '^https?://[^@?#[:space:]]+$'),
  token_url text check (token_url ~ '^https?://[^@?#[:space:]]+$'),
  client_id text,
  key_id uuid,
  group_id text,
  patients text[] not null default '{}',
  state text not null default 'testing' check (state in ('testing', 'in_use', 'refused', 'ended')),
  created_by uuid not null,
  created_at timestamptz not null default now(),
  check (num_nonnulls(token_url, client_id, key_id) in (0, 3)),
  foreign key (key_id, clinic_id) references ehr_key (id, clinic_id),
  foreign key (created_by, clinic_id) references app_user (id, clinic_id)
);
create index on ehr_connection (clinic_id, created_at desc);
create unique index one_ehr_in_use on ehr_connection (clinic_id) where state = 'in_use';
create unique index one_ehr_in_testing on ehr_connection (clinic_id) where state = 'testing';

grant select (id, clinic_id, public_key, created_at), insert (id, clinic_id, public_key, sealed, key_name, created_by) on ehr_key to app_api;
grant select on ehr_key to app_worker;
grant select, insert (id, clinic_id, kind, url, token_url, client_id, key_id, group_id, patients, created_by), update (state) on ehr_connection to app_api;
grant select, update (state) on ehr_connection to app_worker;
alter table ehr_key enable row level security;
alter table ehr_connection enable row level security;
create policy admin_read on ehr_key for select to app_api using (clinic_id = (select my_clinic()) and (select i_am('administrator')));
create policy admin_add on ehr_key for insert to app_api
  with check (clinic_id = (select my_clinic()) and created_by = (select my_id()) and (select i_am('administrator')));
create policy worker_read on ehr_key for select to app_worker using (clinic_id = (select job_clinic()));
create policy admin_read on ehr_connection for select to app_api using (clinic_id = (select my_clinic()) and (select i_am('administrator')));
-- Where patient data is asked from is as serious as who may see it, so it needs the password again.
create policy admin_add on ehr_connection for insert to app_api
  with check (clinic_id = (select my_clinic()) and created_by = (select my_id()) and state = 'testing' and (select i_am('administrator')) and (select just_confirmed()));
create policy admin_end on ehr_connection for update to app_api
  using (clinic_id = (select my_clinic()) and state = 'in_use' and (select i_am('administrator')) and (select just_confirmed())) with check (state = 'ended');
create policy worker_read on ehr_connection for select to app_worker using (clinic_id = (select job_clinic()));
create policy worker_decide on ehr_connection for update to app_worker
  using (clinic_id = (select job_clinic()) and state in ('testing', 'in_use')) with check (state in ('in_use', 'refused', 'ended'));

create function only_tested_settings() returns trigger language plpgsql as $$
begin
  if old.state <> new.state and (old.state, new.state) not in (('testing', 'in_use'), ('testing', 'refused'), ('in_use', 'ended')) then
    raise exception 'an EHR connection is used only after its test' using errcode = 'restrict_violation';
  end if;
  if new.state = 'ended' then new.patients := '{}'; end if;
  return new;
end $$;
create trigger only_tested_settings before update on ehr_connection for each row execute function only_tested_settings();

-- Settings that are no longer needed keep no patient ids.
create function forget_refused_patients() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  update ehr_connection set patients = '{}' where clinic_id = new.clinic_id and state = 'refused' and id <> new.id;
  return null;
end $$;
create trigger forget_refused_patients after insert on ehr_connection for each row execute function forget_refused_patients();
create constraint trigger recorded after insert or update or delete on ehr_key deferrable initially deferred
  for each row when (starts_with(current_user, 'app_')) execute function must_be_recorded();
create constraint trigger recorded after insert or update or delete on ehr_connection deferrable initially deferred
  for each row when (starts_with(current_user, 'app_')) execute function must_be_recorded();

-- Everyone on the team may know that there is an EHR, but not its settings.
create function has_ehr() returns boolean language sql stable security definer set search_path = public, pg_temp
begin atomic select exists (select from ehr_connection where clinic_id = my_clinic() and state = 'in_use'); end;
revoke all on function has_ehr from public;
grant execute on function has_ehr to app_api;

-- The EHR that the ids of the patients come from. The same id can mean someone else in another EHR, so when
-- the EHR changes every patient is matched again by record number, name and birth date.
alter table clinic add column ehr_address text;

create function use_ehr(address text) returns int language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare
  before text;
  unlinked int;
begin
  perform pg_advisory_xact_lock(hashtextextended('ehr of ' || job_clinic(), 0));
  select ehr_address into before from clinic where id = job_clinic();
  if before = address then return 0; end if;
  update clinic set ehr_address = address where id = job_clinic();
  if before is null then return 0; end if;
  update request set ehr_order_id = 'earlier/' || id || '/' || ehr_order_id where clinic_id = job_clinic() and ehr_order_id is not null and not starts_with(ehr_order_id, 'earlier/');
  update patient set ehr_id = 'by-hand-' || id where clinic_id = job_clinic() and not starts_with(ehr_id, 'by-hand-');
  get diagnostics unlinked = row_count;
  return unlinked;
end $$;

-- Asked just before saving. A change of EHR waits until the saving is done.
create function still_uses_ehr(address text) returns boolean language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
  perform pg_advisory_xact_lock_shared(hashtextextended('ehr of ' || job_clinic(), 0));
  return exists (select from clinic where id = job_clinic() and ehr_address = address);
end $$;
revoke all on function use_ehr, still_uses_ehr from public;
grant execute on function use_ehr, still_uses_ehr to app_worker;
