-- Every patient table carries clinic_id. Links include it, so a row can never point into another clinic.

create table instance (
  only_row boolean primary key default true check (only_row),
  mode text not null check (mode in ('demo', 'real')),
  created_at timestamptz not null default now()
);

-- People and access

create table clinic (
  id uuid primary key default uuidv7(),
  name text not null,
  time_zone text not null default 'America/New_York',
  remind_after_days int not null default 2 check (remind_after_days between 1 and 30),
  -- Patient data is deleted this long after a request closed. Empty means never.
  keep_days int check (keep_days between 365 and 36500)
);

-- Days the clinic is closed, so reminders count working days only.
create table closed_day (
  clinic_id uuid not null references clinic,
  day date not null,
  name text not null,
  primary key (clinic_id, day)
);

create table app_user (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null references clinic,
  name text not null,
  email text not null,
  password_hash text,
  active boolean not null default true,
  failed_sign_ins int not null default 0,
  paused_until timestamptz,
  unique (id, clinic_id)
);
create unique index on app_user (lower(email));
create index on app_user (clinic_id);

create table user_role (
  user_id uuid not null references app_user,
  role text not null check (role in ('specialist', 'manager', 'administrator')),
  primary key (user_id, role)
);

create table session (
  token_hash bytea primary key,
  user_id uuid not null references app_user,
  created_at timestamptz not null default now(),
  last_seen_at timestamptz not null default now(),
  expires_at timestamptz not null default now() + interval '12 hours',
  confirmed_tx xid8
);
create index on session (user_id);

-- One-time links to set a password. Only a hash is kept, so the database cannot reveal a working link.
create table password_link (
  token_hash bytea primary key,
  user_id uuid not null references app_user,
  purpose text not null check (purpose in ('invite', 'reset')),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  used_at timestamptz
);
create index on password_link (user_id, created_at);

-- Policies and checklists of each clinic, written by its staff or started from the library. Approved versions never change.

create table policy (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null references clinic,
  code text not null,
  title text not null,
  region text not null,
  unique (clinic_id, code),
  unique (id, clinic_id)
);

create table policy_version (
  id uuid primary key default uuidv7(),
  policy_id uuid not null references policy,
  label text not null,
  effective_from date not null,
  content text not null,
  content_sha256 bytea not null,
  source_url text not null check (source_url ~ '^https://'),
  fetched_at timestamptz not null default now(),
  unique (policy_id, content_sha256)
);

create table policy_check (
  id uuid primary key default uuidv7(),
  policy_id uuid not null references policy,
  checked_at timestamptz not null default now(),
  outcome text not null check (outcome in ('same', 'changed', 'failed')),
  new_version_id uuid references policy_version,
  check ((outcome = 'changed') = (new_version_id is not null))
);

create table checklist (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null references clinic,
  treatment text not null,
  region text not null,
  name text not null,
  payer text not null,
  policy_id uuid not null,
  library_id text,
  -- Codes that mean this treatment in an EHR order, as "system|code". Entered by the clinic.
  order_codes text[] not null default '{}',
  unique (clinic_id, treatment, region),
  unique (clinic_id, library_id),
  unique (id, clinic_id),
  foreign key (policy_id, clinic_id) references policy (id, clinic_id)
);

create table checklist_version (
  id uuid primary key default uuidv7(),
  checklist_id uuid not null,
  clinic_id uuid not null,
  number int not null,
  answer_days int not null check (answer_days between 1 and 365),
  approval_days int not null check (approval_days between 1 and 3650),
  based_on_id uuid references checklist_version,
  library_edition int,
  state text not null default 'draft' check (state in ('draft', 'in_review', 'approved')),
  effective_from date,
  created_by uuid not null references app_user,
  approved_by uuid references app_user,
  approved_at timestamptz,
  editors uuid[] not null default '{}',
  foreign key (checklist_id, clinic_id) references checklist (id, clinic_id),
  unique (id, clinic_id),
  unique (checklist_id, number),
  check (approved_by <> created_by),
  check (state <> 'approved' or (approved_by is not null and approved_at is not null and effective_from is not null))
);
create unique index on checklist_version (checklist_id, effective_from) where state = 'approved';
create unique index one_open_draft on checklist_version (checklist_id) where state <> 'approved';

-- answer_days: how long the payer has to answer. approval_days: how long an approval lasts, counting the day it was given.

-- The title names the topic and never the target, because questions to doctors use it.
create table checklist_item (
  id uuid primary key default uuidv7(),
  version_id uuid not null references checklist_version,
  item_key text not null,
  position int not null,
  section text not null,
  title text not null,
  wording text not null,
  applies_to text not null default 'both' check (applies_to in ('first', 'repeat', 'both')),
  rule jsonb not null,
  policy_version_id uuid not null references policy_version,
  policy_quote text,
  retired boolean not null default false,
  editors uuid[] not null default '{}',
  unique (version_id, item_key),
  unique (id, version_id)
);

create table checklist_suggestion (
  id uuid primary key default uuidv7(),
  -- The approved version it would change. A person carries it over into their own draft.
  version_id uuid not null references checklist_version,
  policy_version_id uuid not null references policy_version,
  made_by text not null check (made_by in ('ai', 'person')),
  action text not null check (action in ('add', 'edit', 'retire')),
  item_key text,
  suggested_wording text,
  policy_quote text not null,
  state text not null default 'open' check (state in ('open', 'accepted', 'changed', 'rejected')),
  final_wording text,
  decided_by uuid references app_user,
  decided_at timestamptz,
  check ((action = 'add') = (item_key is null)),
  check ((state = 'open') = (decided_by is null))
);

-- Patients and requests

create table patient (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null references clinic,
  ehr_id text not null,
  mrn text not null,
  name text not null,
  born date not null,
  medicare_number text,
  unique (clinic_id, ehr_id),
  unique (clinic_id, mrn),
  unique (id, clinic_id)
);

create table request (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null,
  patient_id uuid not null,
  ehr_order_id text,
  treatment text not null,
  region text not null,
  round text not null check (round in ('first', 'repeat')),
  planned_on date,
  approval_needed text not null default 'unknown' check (approval_needed in ('yes', 'no', 'unknown')),
  approval_reason text,
  status text not null default 'new' check (status in ('new', 'searching', 'needs_review', 'waiting_for_doctor', 'ready', 'sent', 'approved', 'partly_approved', 'not_approved', 'rejected', 'closed')),
  checklist_version_id uuid,
  previous_request_id uuid,
  assigned_to uuid,
  version int not null default 1,
  created_at timestamptz not null default now(),
  closed_at timestamptz,
  unique (id, clinic_id),
  unique (id, patient_id, clinic_id),
  unique (id, checklist_version_id),
  foreign key (checklist_version_id, clinic_id) references checklist_version (id, clinic_id),
  foreign key (patient_id, clinic_id) references patient (id, clinic_id),
  foreign key (previous_request_id, patient_id, clinic_id) references request (id, patient_id, clinic_id),
  foreign key (assigned_to, clinic_id) references app_user (id, clinic_id)
);
-- The work list: open requests in one clinic, most urgent first.
create unique index one_per_order on request (clinic_id, ehr_order_id) where ehr_order_id is not null and previous_request_id is null;
create index request_worklist on request (clinic_id, planned_on, id) where status <> 'closed';
create index on request (assigned_to) where status <> 'closed';
create index on request (patient_id);
create index on request (previous_request_id) where previous_request_id is not null;
create index on request (checklist_version_id, planned_on) where status not in ('sent', 'closed');
create unique index on request (clinic_id, ehr_order_id) where previous_request_id is null;

-- Files and pages

-- One row per file on disk or in a bucket. The key is random and says nothing about the patient.
-- A row is saved first, then the file, then the row is marked ready. Removal runs the other way.
create table stored_file (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null,
  patient_id uuid not null,
  kind text not null check (kind in ('document', 'page_image', 'package')),
  object_key uuid not null unique default gen_random_uuid(),
  media_type text not null check (media_type in ('application/pdf', 'image/jpeg', 'image/png', 'image/tiff', 'text/plain', 'text/html', 'application/xml')),
  bytes bigint not null check (bytes > 0),
  sha256 bytea not null,
  key_name text not null,
  state text not null default 'saving' check (state in ('saving', 'ready', 'removing')),
  created_at timestamptz not null default now(),
  unique (id, patient_id, clinic_id),
  foreign key (patient_id, clinic_id) references patient (id, clinic_id)
);
create unique index one_copy on stored_file (patient_id, sha256) where kind = 'document' and state = 'ready';
create index on stored_file (patient_id);
create index on stored_file (created_at) where state <> 'ready';

create table document (
  id uuid primary key default uuidv7(),
  clinic_id uuid not null,
  patient_id uuid not null,
  source text not null check (source in ('ehr', 'upload')),
  ehr_ref text,
  title text not null,
  written_on date,
  author text,
  signed text not null default 'unknown' check (signed in ('yes', 'no', 'unknown')),
  usable text not null default 'checking' check (usable in ('checking', 'yes', 'wrong_patient', 'entered_in_error', 'unreadable')),
  file_id uuid not null unique,
  added_by uuid,
  added_at timestamptz not null default now(),
  unique (id, patient_id, clinic_id),
  check (source <> 'upload' or added_by is not null),
  foreign key (file_id, patient_id, clinic_id) references stored_file (id, patient_id, clinic_id),
  foreign key (patient_id, clinic_id) references patient (id, clinic_id),
  foreign key (added_by, clinic_id) references app_user (id, clinic_id)
);

create index on document (patient_id);
create unique index one_ehr_note on document (patient_id, ehr_ref) where ehr_ref is not null;

create table document_page (
  document_id uuid not null,
  patient_id uuid not null,
  clinic_id uuid not null,
  number int not null,
  body text not null,
  handwritten boolean not null default false,
  cleared boolean not null default false,
  reader text not null,
  image_file_id uuid unique,
  primary key (document_id, number),
  unique (document_id, number, patient_id, clinic_id),
  foreign key (document_id, patient_id, clinic_id) references document (id, patient_id, clinic_id),
  foreign key (image_file_id, patient_id, clinic_id) references stored_file (id, patient_id, clinic_id)
);

-- Work queue

create table job (
  id uuid primary key default uuidv7(),
  clinic_id uuid references clinic,
  kind text not null check (kind in ('read_document', 'find_orders', 'fetch_record', 'find_proof', 'build_package', 'check_policy', 'suggest_changes')),
  request_id uuid,
  patient_id uuid,
  input jsonb not null default '{}',
  same_work_key text not null unique,
  state text not null default 'waiting' check (state in ('waiting', 'running', 'done', 'failed')),
  attempt int not null default 0,
  max_attempts int not null default 3,
  run_after timestamptz not null default now(),
  claim uuid,
  lease_until timestamptz,
  -- The time all its tries took, so each clinic gets a fair share of the workers.
  started_at timestamptz,
  ended_at timestamptz,
  time_used interval not null default '0',
  error_code text,
  created_at timestamptz not null default now(),
  unique (id, request_id, patient_id, clinic_id),
  check (clinic_id is not null and (kind in ('check_policy', 'suggest_changes', 'find_orders') or patient_id is not null)),
  foreign key (patient_id, clinic_id) references patient (id, clinic_id),
  foreign key (request_id, patient_id, clinic_id) references request (id, patient_id, clinic_id)
);
create index on job (run_after, id) where state = 'waiting';
create index on job (request_id);
create index on job (ended_at);
create index on job (lease_until) where state = 'running';

create table ai_run (
  id uuid primary key default uuidv7(),
  job_id uuid not null references job on delete cascade,
  attempt int not null,
  model text not null,
  model_sha256 bytea,
  instructions_version text not null,
  seconds numeric not null,
  refused_quotes int not null default 0,
  finished_at timestamptz not null default now(),
  unique (job_id, attempt)
);

-- Proof

create table item_result (
  request_id uuid not null,
  patient_id uuid not null,
  clinic_id uuid not null,
  checklist_version_id uuid not null,
  item_id uuid not null,
  status text not null check (status in ('found', 'not_met', 'unclear', 'missing', 'could_not_check', 'not_needed')),
  looked_in jsonb not null default '[]',
  -- The page that comes nearest when nothing answers the item.
  closest jsonb,
  -- What the item said before a person settled it, so that step can be taken back.
  before_settling text,
  settled_by uuid,
  settled_at timestamptz,
  settle_note text,
  primary key (request_id, item_id),
  check ((settled_by is null) = (settled_at is null)),
  check (status <> 'not_needed' or settled_by is not null),
  foreign key (request_id, patient_id, clinic_id) references request (id, patient_id, clinic_id),
  foreign key (request_id, checklist_version_id) references request (id, checklist_version_id),
  foreign key (item_id, checklist_version_id) references checklist_item (id, version_id),
  foreign key (settled_by, clinic_id) references app_user (id, clinic_id)
);

create table proof (
  id uuid primary key default uuidv7(),
  request_id uuid not null,
  item_id uuid not null,
  patient_id uuid not null,
  clinic_id uuid not null,
  document_id uuid,
  page_number int,
  quote text,
  fhir_ref text,
  value jsonb not null default '{}',
  found_by text not null check (found_by in ('ai', 'code', 'person')),
  ai_run_id uuid references ai_run,
  state text not null default 'suggested' check (state in ('suggested', 'accepted', 'rejected')),
  decided_by uuid,
  decided_at timestamptz,
  added_at timestamptz not null default now(),
  check ((state = 'suggested') = (decided_by is null)),
  check ((document_id is not null and page_number is not null and quote is not null) or fhir_ref is not null),
  check (found_by <> 'ai' or ai_run_id is not null),
  foreign key (request_id, item_id) references item_result (request_id, item_id),
  foreign key (request_id, patient_id, clinic_id) references request (id, patient_id, clinic_id),
  foreign key (document_id, page_number, patient_id, clinic_id) references document_page (document_id, number, patient_id, clinic_id),
  foreign key (decided_by, clinic_id) references app_user (id, clinic_id)
);
create index on proof (request_id, item_id);
create index on proof (document_id);

-- One message can ask about several items. Staff copy it into the EHR, and each item is answered on its own.
create table doctor_question (
  id uuid primary key default uuidv7(),
  request_id uuid not null,
  patient_id uuid not null,
  clinic_id uuid not null,
  wording text not null,
  written_by uuid not null,
  copied_at timestamptz not null default now(),
  unique (id, request_id, patient_id, clinic_id),
  foreign key (request_id, patient_id, clinic_id) references request (id, patient_id, clinic_id),
  foreign key (written_by, clinic_id) references app_user (id, clinic_id)
);
create index on doctor_question (request_id);

create table doctor_question_item (
  question_id uuid not null,
  request_id uuid not null,
  patient_id uuid not null,
  clinic_id uuid not null,
  item_id uuid not null,
  outcome text not null default 'waiting' check (outcome in ('waiting', 'answered', 'cannot_confirm', 'withdrawn')),
  document_id uuid,
  closed_at timestamptz,
  closed_by uuid,
  primary key (question_id, item_id),
  check ((outcome = 'waiting') = (closed_at is null)),
  check ((outcome = 'answered') = (document_id is not null)),
  check (outcome not in ('cannot_confirm', 'withdrawn') or closed_by is not null),
  foreign key (question_id, request_id, patient_id, clinic_id) references doctor_question (id, request_id, patient_id, clinic_id),
  foreign key (request_id, item_id) references item_result (request_id, item_id),
  foreign key (document_id, patient_id, clinic_id) references document (id, patient_id, clinic_id),
  foreign key (closed_by, clinic_id) references app_user (id, clinic_id)
);
create unique index one_open_question on doctor_question_item (request_id, item_id) where outcome = 'waiting';
create index on doctor_question_item (request_id, item_id);
create index on doctor_question_item (document_id) where document_id is not null;

-- What was sent and what came back

create table package (
  id uuid primary key default uuidv7(),
  request_id uuid not null,
  patient_id uuid not null,
  clinic_id uuid not null,
  number int not null,
  file_id uuid not null unique,
  pages int not null check (pages > 0),
  -- What each page is, in order.
  outline jsonb not null default '[]',
  fingerprint bytea not null,
  built_by uuid not null,
  built_at timestamptz not null default now(),
  unique (request_id, number),
  unique (id, request_id),
  foreign key (request_id, patient_id, clinic_id) references request (id, patient_id, clinic_id),
  foreign key (file_id, patient_id, clinic_id) references stored_file (id, patient_id, clinic_id),
  foreign key (built_by, clinic_id) references app_user (id, clinic_id)
);

create table submission (
  request_id uuid primary key,
  clinic_id uuid not null,
  package_id uuid not null,
  method text not null check (method in ('portal', 'fax', 'mail', 'esmd')),
  expedited boolean not null default false,
  sent_on date not null,
  received_on date,
  recorded_by uuid not null,
  foreign key (request_id, clinic_id) references request (id, clinic_id),
  foreign key (package_id, request_id) references package (id, request_id),
  foreign key (recorded_by, clinic_id) references app_user (id, clinic_id)
);

create table decision (
  request_id uuid primary key references submission,
  clinic_id uuid not null,
  outcome text not null check (outcome in ('approved', 'partly_approved', 'not_approved', 'rejected')),
  tracking_number text,
  decided_on date not null,
  last_valid_day date,
  reasons text,
  recorded_by uuid not null,
  check (outcome = 'rejected' or tracking_number is not null),
  foreign key (request_id, clinic_id) references request (id, clinic_id),
  foreign key (recorded_by, clinic_id) references app_user (id, clinic_id)
);

-- History of every action. No medical details. Each row is chained to the one before it.

create table audit_event (
  id bigint generated always as identity primary key,
  at timestamptz not null default now(),
  clinic_id uuid references clinic,
  actor_kind text not null check (actor_kind in ('user', 'job', 'system')),
  actor_id uuid,
  area text not null check (area in ('request', 'access', 'checklist', 'account')),
  action text not null,
  patient_id uuid,
  source inet,
  target_kind text,
  target_id uuid,
  request_id uuid,
  result text not null check (result in ('ok', 'refused', 'failed')),
  tx xid8 not null default pg_current_xact_id(),
  previous_hash bytea not null,
  hash bytea not null unique
);

-- area: request = work on a request, access = views, searches, prints and exports,
-- account = sign-ins and roles. It decides who may read the row. Details stay in the patient tables.
create index on audit_event (tx);
create index on audit_event (clinic_id, area, id);
create index on audit_event (patient_id, id) where patient_id is not null;
create index on audit_event (request_id, id) where request_id is not null;
create index on audit_event (clinic_id, id);
create index on audit_event (actor_id, id);
