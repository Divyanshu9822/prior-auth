-- Who may do what, enforced by PostgreSQL itself.
-- Each part of the system has its own login and can do only its own job:
--   app_api        acts for a signed-in person
--   app_worker     finds proof and builds packages, for one clinic at a time
--   app_reader     turns files into text, nothing else
--   app_retention  removes patient data when the clinic's rule says so, only through the functions below

grant usage on schema public to app_api, app_worker, app_reader, app_retention;

-- Who is asking. The API sets app.user_id for each transaction. The clinic and roles are looked up, never taken from the API.

create function my_id() returns uuid language sql stable
return nullif(current_setting('app.user_id', true), '')::uuid;

create function my_clinic() returns uuid language sql stable security definer set search_path = public, pg_temp
begin atomic select clinic_id from app_user where id = my_id() and active; end;

create function i_am(variadic wanted text[]) returns boolean language sql stable security definer set search_path = public, pg_temp
begin atomic select exists (select from user_role r join app_user u on u.id = r.user_id where u.id = my_id() and u.active and r.role = any (wanted)); end;

create function job_clinic() returns uuid language sql stable
return nullif(current_setting('app.clinic_id', true), '')::uuid;

-- Sign-in. The API can use these functions but cannot read or write sessions, links or password hashes itself.
-- find_login gives it one hash at a time, and locks the account so two tries cannot be checked at once.

create function find_login(wanted text) returns table (user_id uuid, clinic_id uuid, password_hash text, paused_until timestamptz)
language sql volatile security definer set search_path = public, pg_temp
begin atomic
  select id, clinic_id, case when paused_until > now() then null else password_hash end, paused_until
  from app_user where lower(email) = lower(wanted) and active for no key update;
end;

-- From the fifth wrong password in a row, each one adds a longer pause, up to 15 minutes.
create function sign_in_failed(who uuid) returns void
language sql volatile security definer set search_path = public, pg_temp
begin atomic
  update app_user set failed_sign_ins = failed_sign_ins + 1,
    paused_until = case when failed_sign_ins >= 4 then now() + least(power(2, least(failed_sign_ins, 10) - 4), 15) * interval '1 minute' end
  where id = who;
end;

create function start_session(token bytea) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
  update app_user set failed_sign_ins = 0, paused_until = null
    where id = my_id() and active and password_hash is not null and (paused_until is null or paused_until <= now());
  if not found then raise exception 'this account cannot sign in now' using errcode = 'insufficient_privilege'; end if;
  insert into session (token_hash, user_id) values (token, my_id());
end $$;

create function find_session(wanted bytea, active boolean default true) returns uuid
language sql volatile security definer set search_path = public, pg_temp
begin atomic
  update session s set last_seen_at = case when find_session.active then now() else s.last_seen_at end from app_user u
  where s.token_hash = wanted and u.id = s.user_id and u.active and s.expires_at > now() and s.last_seen_at > now() - interval '15 minutes'
  returning s.user_id;
end;

create function end_session(wanted bytea) returns void
language sql volatile security definer set search_path = public, pg_temp
begin atomic delete from session where token_hash = wanted; end;

-- Changing someone's access needs the administrator's password again, for every save.
-- The API checks the password, then calls this in the same transaction, which is the only one it counts for.
create function password_confirmed(token bytea) returns void
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
  update session s set confirmed_tx = pg_current_xact_id() from app_user u
    where s.token_hash = token and s.user_id = my_id() and u.id = s.user_id and u.active and (u.paused_until is null or u.paused_until <= now())
      and s.expires_at > now() and s.last_seen_at > now() - interval '15 minutes';
  if not found then raise exception 'sign in again' using errcode = 'insufficient_privilege'; end if;
end $$;

create function just_confirmed() returns boolean language sql stable security definer set search_path = public, pg_temp
begin atomic select exists (select from session where user_id = my_id() and confirmed_tx = pg_current_xact_id_if_assigned()); end;

-- Passwords change only through a one-time link sent to the person's own email.
-- Nobody signed in: "forgot password", three links an hour at most. Signed in: an administrator helping someone in their clinic.
create function make_password_link(wanted text, token bytea) returns table (email text, purpose text)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare person app_user;
begin
  select * into person from app_user u where lower(u.email) = lower(wanted) and u.active for no key update;
  if not found then return; end if;
  if my_id() is not null and not (i_am('administrator') and person.clinic_id = my_clinic() and just_confirmed()) then
    raise exception 'only an administrator who confirmed their password can do this' using errcode = 'insufficient_privilege';
  end if;
  if my_id() is null and (select count(*) from password_link l where l.user_id = person.id and l.created_at > now() - interval '1 hour') >= 3 then return; end if;
  update password_link l set expires_at = now() where l.user_id = person.id and l.used_at is null and l.expires_at > now();
  return query insert into password_link as l (token_hash, user_id, purpose, expires_at)
    values (token, person.id, case when person.password_hash is null then 'invite' else 'reset' end,
      now() + case when person.password_hash is null then interval '24 hours' else interval '30 minutes' end)
    returning person.email, l.purpose;
end $$;

-- Setting a password uses up the link and signs the person out everywhere.
create function use_password_link(token bytea, new_hash text) returns uuid
language plpgsql volatile security definer set search_path = public, pg_temp as $$
declare who uuid;
begin
  update password_link l set used_at = now() from app_user u
    where l.token_hash = token and l.used_at is null and l.expires_at > now() and u.id = l.user_id and u.active returning l.user_id into who;
  if who is null then return null; end if;
  update app_user set password_hash = new_hash, failed_sign_ins = 0, paused_until = null where id = who;
  delete from session where user_id = who;
  return who;
end $$;

-- Switching an account off ends its sessions and links for good, so switching it on again does not bring them back.
create function end_access() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  delete from session where user_id = new.id;
  update password_link set expires_at = now() where user_id = new.id and used_at is null and expires_at > now();
  return null;
end $$;
create trigger end_access after update of active on app_user for each row when (old.active and not new.active) execute function end_access();

-- Administrators never see patients, so they cannot hold a role that does. The lock stops two changes from slipping past each other.
create function administrator_stands_alone() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  perform from app_user where id = new.user_id for update;
  if exists (select from user_role where user_id = new.user_id and (role = 'administrator') <> (new.role = 'administrator')) then
    raise exception 'an administrator cannot have another role' using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger administrator_stands_alone before insert or update on user_role for each row execute function administrator_stands_alone();

create function forget_old_sign_ins() returns void
language sql volatile security definer set search_path = public, pg_temp
begin atomic
  delete from session where expires_at < now();
  delete from password_link where expires_at < now() - interval '1 day';
end;

revoke all on function find_login, sign_in_failed, start_session, find_session, end_session, make_password_link, use_password_link, forget_old_sign_ins, password_confirmed, just_confirmed, my_clinic, i_am from public;
grant execute on function find_login, sign_in_failed, start_session, find_session, end_session, make_password_link, use_password_link, password_confirmed, just_confirmed, my_clinic, i_am to app_api;
grant execute on function forget_old_sign_ins to app_retention;

-- Row rules for patient tables. When a table has several update rules, PostgreSQL combines their checks,
-- so every check must name its own role.

do $$
declare t text;
begin
  foreach t in array array['patient', 'request', 'stored_file', 'document', 'document_page', 'item_result', 'proof', 'doctor_question', 'doctor_question_item', 'package', 'submission', 'decision'] loop
    execute format('alter table %I enable row level security', t);
    execute format('create policy staff_read on %I for select to app_api using (clinic_id = (select my_clinic()) and (select i_am(''specialist'', ''manager'')))', t);
    execute format('grant select on %I to app_api', t);
  end loop;
  foreach t in array array['patient', 'request', 'stored_file', 'document', 'document_page', 'item_result', 'proof', 'doctor_question', 'doctor_question_item', 'package'] loop
    execute format('create policy worker_read on %I for select to app_worker using (clinic_id = (select job_clinic()))', t);
    execute format('grant select on %I to app_worker', t);
  end loop;
end $$;

-- What a specialist may write. Decisions always carry their own name.

grant insert on patient, request, stored_file, document, doctor_question, doctor_question_item, item_result, proof, package, submission, decision to app_api;
grant update (status, planned_on, round, region, approval_needed, approval_reason, checklist_version_id, assigned_to, version) on request to app_api;
grant update (status, settled_by, settled_at, settle_note, before_settling) on item_result to app_api;
grant update (state, decided_by, decided_at) on proof to app_api;
grant update (outcome, document_id, closed_at, closed_by) on doctor_question_item to app_api;
grant update (state) on stored_file to app_api, app_worker, app_reader;
grant update (usable) on document to app_api;

do $$
declare rule record;
begin
  for rule in select * from (values
    ('patient', 'true'), ('request', 'status in (''needs_review'', ''searching'') and previous_request_id is null'),
    ('stored_file', 'kind in (''document'', ''package'') and state = ''saving'''),
    ('package', 'built_by = (select my_id())'),
    ('document', 'added_by = (select my_id()) and source = ''upload'' and usable = ''checking'''),
    ('doctor_question_item', 'outcome = ''waiting'''),
    ('doctor_question', 'written_by = (select my_id())'),
    ('item_result', 'settled_by is null or settled_by = (select my_id())'),
    ('proof', 'found_by = ''person'' and document_id is not null and decided_by = (select my_id())'),
    ('submission', 'recorded_by = (select my_id())'),
    ('decision', 'recorded_by = (select my_id())')) as v(name, own) loop
    execute format('create policy specialist_add on %I for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am(''specialist'')) and (%s))', rule.name, rule.own);
  end loop;
end $$;

create policy staff_change on request for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('specialist', 'manager')));
create policy specialist_change on item_result for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('specialist'))) with check (settled_by is null or settled_by = (select my_id()));
create policy specialist_change on proof for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('specialist'))) with check (decided_by = (select my_id()));
create policy specialist_change on doctor_question_item for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('specialist')) and outcome = 'waiting') with check (closed_by = (select my_id()));
create policy specialist_change on stored_file for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('specialist')) and kind in ('document', 'package') and state = 'saving') with check (state = 'ready');
-- Staff can set a file aside. Only the document reader can clear one for use.
create policy specialist_change on document for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('specialist'))) with check (usable not in ('yes', 'checking'));

-- A manager may only reassign.
create function manager_only_assigns() returns trigger language plpgsql as $$
begin
  if current_user = 'app_api' then
    if (to_jsonb(new) - 'assigned_to' - 'version') is distinct from (to_jsonb(old) - 'assigned_to' - 'version') and not i_am('specialist') then
      raise exception 'a manager can only change who a request is assigned to' using errcode = 'insufficient_privilege';
    end if;
  end if;
  return new;
end $$;
create trigger manager_only_assigns before update on request for each row execute function manager_only_assigns();

-- A new try is a new request, so what was sent never changes. The proof comes along with the names of those who confirmed it.
-- The items the payer did not accept are open again.
create function start_next_try(old uuid, reopen uuid[]) returns uuid language plpgsql security definer set search_path = public, pg_temp as $$
declare made uuid;
begin
  if not i_am('specialist') then raise exception 'only a specialist can start a new try' using errcode = 'insufficient_privilege'; end if;
  update request set status = 'closed', version = version + 1
    where id = old and clinic_id = my_clinic() and status in ('not_approved', 'rejected');
  if not found then raise exception 'this request has no refusal to answer' using errcode = 'restrict_violation'; end if;
  insert into request (clinic_id, patient_id, treatment, region, round, planned_on, approval_needed, approval_reason, status, checklist_version_id, previous_request_id, assigned_to)
    select clinic_id, patient_id, treatment, region, round, planned_on, approval_needed, approval_reason,
      case when cardinality(reopen) > 0 then 'needs_review' else 'ready' end, checklist_version_id, id, my_id() from request where id = old
    returning id into made;
  insert into item_result (request_id, patient_id, clinic_id, checklist_version_id, item_id, status, looked_in)
    select made, patient_id, clinic_id, checklist_version_id, item_id, case status when 'not_needed' then 'missing' else status end, looked_in
    from item_result where request_id = old;
  insert into proof (request_id, item_id, patient_id, clinic_id, document_id, page_number, quote, fhir_ref, value, found_by, ai_run_id, state, decided_by, decided_at)
    select made, item_id, patient_id, clinic_id, document_id, page_number, quote, fhir_ref, value, found_by, ai_run_id,
      case when item_id = any (reopen) then 'suggested' else state end,
      case when item_id = any (reopen) then null else decided_by end, case when item_id = any (reopen) then null else decided_at end
    from proof where request_id = old and state = 'accepted';
  update item_result r set status = o.status, settled_by = o.settled_by, settled_at = o.settled_at, settle_note = o.settle_note
    from item_result o where o.request_id = old and r.request_id = made and r.item_id = o.item_id and o.settled_by is not null and not o.item_id = any (reopen);
  return made;
end $$;
revoke all on function start_next_try from public;
grant execute on function start_next_try to app_api;

-- Takes back the last answer, for the person who gave it and only for a short time. Everything that changed with it
-- carries the same moment, so exactly that comes back.
create function take_back_answer(wanted_request uuid, wanted_item uuid) returns boolean language plpgsql security definer set search_path = public, pg_temp as $$
declare answer item_result;
begin
  if not i_am('specialist') then raise exception 'only a specialist can take back an answer' using errcode = 'insufficient_privilege'; end if;
  select * into answer from item_result
    where request_id = wanted_request and item_id = wanted_item and clinic_id = my_clinic()
      and settled_by = my_id() and settled_at > now() - interval '10 minutes' and before_settling is not null
    for update;
  if not found or exists (select from submission where request_id = wanted_request) then return false; end if;
  -- Only a proof added with this answer goes away. An older one was there before, so it is offered again.
  update proof set state = 'rejected' where request_id = wanted_request and item_id = wanted_item
    and decided_by = my_id() and decided_at = answer.settled_at and found_by = 'person' and added_at = answer.settled_at;
  update proof set state = 'suggested', decided_by = null, decided_at = null
    where request_id = wanted_request and item_id = wanted_item
      and decided_by = my_id() and decided_at = answer.settled_at and not (found_by = 'person' and added_at = answer.settled_at);
  update doctor_question_item set outcome = 'waiting', document_id = null, closed_at = null, closed_by = null
    where request_id = wanted_request and item_id = wanted_item and closed_by = my_id() and closed_at = answer.settled_at;
  update item_result set status = answer.before_settling, settled_by = null, settled_at = null, settle_note = null, before_settling = null
    where request_id = wanted_request and item_id = wanted_item;
  return true;
end $$;
revoke all on function take_back_answer from public;
grant execute on function take_back_answer to app_api;

-- The worker suggests. It can never accept proof, settle an item or record a decision.

grant insert on patient, stored_file, document, item_result, proof, ai_run to app_worker;
grant update (status, version) on request to app_worker;
grant update (status, looked_in, closest) on item_result to app_worker;
create policy worker_add on patient for insert to app_worker with check (clinic_id = (select job_clinic()));
create policy worker_add on document for insert to app_worker with check (clinic_id = (select job_clinic()) and source = 'ehr' and usable <> 'yes');
create policy worker_add on stored_file for insert to app_worker with check (clinic_id = (select job_clinic()) and kind = 'document' and state = 'saving');
create policy worker_change on stored_file for update to app_worker using (clinic_id = (select job_clinic()) and state = 'saving') with check (state = 'ready');
-- The worker may add requests it found in the EHR, link a patient added by hand to their EHR record, take back a
-- suggestion of its own, and set a note aside when the EHR says it was a mistake.
grant insert on request to app_worker;
grant select on decision to app_worker;
create policy worker_read on decision for select to app_worker using (clinic_id = (select job_clinic()));
grant update (ehr_id) on patient to app_worker;
grant update (usable) on document to app_worker;
grant delete on proof to app_worker;
create policy worker_add on request for insert to app_worker
  with check (clinic_id = (select job_clinic()) and status in ('new', 'searching') and assigned_to is null and ehr_order_id is not null);
create policy worker_link on patient for update to app_worker
  using (clinic_id = (select job_clinic()) and starts_with(ehr_id, 'by-hand-')) with check (not starts_with(ehr_id, 'by-hand-'));
create policy worker_set_aside on document for update to app_worker
  using (clinic_id = (select job_clinic()) and source = 'ehr') with check (usable = 'entered_in_error');
create policy worker_take_back on proof for delete to app_worker
  using (clinic_id = (select job_clinic()) and state = 'suggested' and found_by in ('ai', 'code'));
create policy worker_add on item_result for insert to app_worker with check (clinic_id = (select job_clinic()) and settled_by is null);
create policy worker_add on proof for insert to app_worker with check (clinic_id = (select job_clinic()) and state = 'suggested' and found_by in ('ai', 'code'));
create policy worker_change on request for update to app_worker using (clinic_id = (select job_clinic()))
  with check (status in ('searching', 'needs_review', 'waiting_for_doctor', 'ready', 'closed'));
create policy worker_change on item_result for update to app_worker using (clinic_id = (select job_clinic()) and settled_by is null);

-- The reader opens files from outside, so it sees only files, documents and pages.

grant select on document to app_reader;
grant update (usable) on document to app_reader;
grant select, insert on document_page to app_reader;
create policy reader_read on document for select to app_reader using (clinic_id = (select job_clinic()));
create policy reader_change on document for update to app_reader
  using (clinic_id = (select job_clinic()) and usable = 'checking') with check (usable in ('yes', 'wrong_patient', 'unreadable'));
create policy reader_read on document_page for select to app_reader using (clinic_id = (select job_clinic()));
create policy reader_add on document_page for insert to app_reader with check (clinic_id = (select job_clinic())
  and exists (select from document d where d.id = document_id and d.usable = 'checking'));
grant select, insert on stored_file to app_reader;
create policy reader_read on stored_file for select to app_reader using (clinic_id = (select job_clinic()) and kind <> 'package');
create policy reader_add on stored_file for insert to app_reader with check (clinic_id = (select job_clinic()) and kind = 'page_image' and state = 'saving');
create policy reader_change on stored_file for update to app_reader using (clinic_id = (select job_clinic()) and kind = 'page_image' and state = 'saving') with check (state = 'ready');

-- The reader compares a new file with the patient it was added to. It sees that one name and birth date, and no others.
create function person_on_file(wanted uuid) returns table (name text, born date) language sql stable security definer set search_path = public, pg_temp
begin atomic
  select p.name, p.born from document d join patient p on p.id = d.patient_id
  where d.id = wanted and d.usable = 'checking' and d.clinic_id = job_clinic();
end;
revoke all on function person_on_file from public;
grant execute on function person_on_file to app_reader;

-- An upload that stopped halfway leaves a row and maybe a file. Nothing points to them, so both can go.
create function forget_unfinished_files() returns setof uuid language sql security definer set search_path = public, pg_temp
begin atomic
  delete from stored_file where state = 'saving' and created_at < now() - interval '1 hour' returning object_key;
end;
revoke all on function forget_unfinished_files from public;
grant execute on function forget_unfinished_files to app_reader;

-- Yes or no only, so the queue can wait for a patient's files without seeing them.
create function files_being_checked(wanted uuid) returns boolean language sql stable security definer set search_path = public, pg_temp
return exists (select from document where patient_id = wanted and usable = 'checking');
create function clinic_ids() returns setof uuid language sql stable security definer set search_path = public, pg_temp
begin atomic select id from clinic; end;
revoke all on function files_being_checked, clinic_ids from public;
grant execute on function files_being_checked to app_worker, app_reader;
grant execute on function clinic_ids to app_worker, app_retention;

-- A doctor often signs a note days after writing it. The file stays the same, so only its state and version change.
-- When the EHR goes back to an earlier text, the document we already have is used again.
create function update_ehr_note(file_sum bytea, wanted_patient uuid, version text, is_signed text) returns uuid
language sql volatile security definer set search_path = public, pg_temp
begin atomic
  update document d set ehr_ref = version, signed = is_signed, usable = case when d.usable <> 'entered_in_error' then d.usable else (
    select case when count(*) = 0 then 'unreadable' when bool_or(p.cleared) then 'yes' else 'wrong_patient' end from document_page p where p.document_id = d.id) end
  from stored_file f
  where f.id = d.file_id and f.sha256 = file_sum and d.patient_id = wanted_patient and d.clinic_id = job_clinic()
    and d.source = 'ehr' and d.ehr_ref <> version and is_signed in ('yes', 'no', 'unknown')
    and split_part(d.ehr_ref, '/_history/', 1) = split_part(version, '/_history/', 1)
  returning d.id;
end;

-- Opens again what a person settled with a note the EHR has since withdrawn, or no longer shows as signed.
-- What was already sent stays as it was.
create function reopen_withdrawn(wanted_patient uuid) returns table (request_id uuid, item_id uuid) language plpgsql security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
declare lost record;
begin
  perform from request r where r.patient_id = wanted_patient and r.clinic_id = job_clinic() for update;
  for lost in
    select p.id, p.request_id, p.item_id, d.usable = 'entered_in_error' as withdrawn
    from proof p join document d on d.id = p.document_id join request r on r.id = p.request_id
      join item_result i on i.request_id = p.request_id and i.item_id = p.item_id
    where p.patient_id = wanted_patient and p.clinic_id = job_clinic() and p.state = 'accepted' and i.settled_by is not null
      and d.source = 'ehr' and (d.usable = 'entered_in_error' or d.signed <> 'yes')
      and r.status <> 'closed' and not exists (select from submission s where s.request_id = r.id)
  loop
    update proof p set state = case when lost.withdrawn then 'rejected' else 'suggested' end,
      decided_by = case when lost.withdrawn then p.decided_by end, decided_at = case when lost.withdrawn then p.decided_at end where p.id = lost.id;
    update item_result i set status = case when lost.withdrawn then 'could_not_check' else 'unclear' end,
      settled_by = null, settled_at = null, settle_note = null, before_settling = null
      where i.request_id = lost.request_id and i.item_id = lost.item_id;
    update request r set status = 'needs_review', version = r.version + 1 where r.id = lost.request_id;
    request_id := lost.request_id; item_id := lost.item_id;
    return next;
  end loop;
end $$;
revoke all on function update_ehr_note, reopen_withdrawn from public;
grant execute on function update_ehr_note, reopen_withdrawn to app_worker;

-- Removing patients. The clean-up reads and deletes no table itself. It can only ask for what the clinic's rule allows.
-- A patient is outdated when every request closed long enough ago. No rule means never.
create function is_outdated(wanted uuid) returns boolean language sql stable security definer set search_path = public, pg_temp
begin atomic
  select exists (select from patient p join clinic c on c.id = p.clinic_id
    where p.id = wanted and c.id = job_clinic() and c.keep_days is not null and not exists (select from request r
      where r.patient_id = p.id and (r.status <> 'closed' or coalesce(r.closed_at, r.created_at) >= now() - make_interval(days => c.keep_days))));
end;

-- Files marked as removing are left from a removal that stopped halfway.
create function removals_due() returns setof uuid language sql stable security definer set search_path = public, pg_temp
begin atomic
  select p.id from patient p where p.clinic_id = job_clinic()
    and (is_outdated(p.id) or exists (select from stored_file f where f.patient_id = p.id and f.state = 'removing'));
end;

-- Returns the files to delete from disk, or null when there is nothing to do. New requests wait for the lock on the patient,
-- so the rule is checked again once nothing can change. A job that is saving right now makes the removal wait a day.
create function start_removal(wanted uuid) returns uuid[] language plpgsql security definer set search_path = public, pg_temp as $$
declare outdated boolean;
begin
  perform from patient where id = wanted and clinic_id = job_clinic() for update;
  if not found then return null; end if;
  outdated := is_outdated(wanted) and not exists (select from job where patient_id = wanted and state = 'running' and lease_until > now());
  if outdated then
    delete from doctor_question_item where patient_id = wanted;
    delete from doctor_question where patient_id = wanted;
    delete from proof where patient_id = wanted;
    delete from item_result where patient_id = wanted;
    delete from decision where request_id in (select id from request where patient_id = wanted);
    delete from submission where request_id in (select id from request where patient_id = wanted);
    delete from package where patient_id = wanted;
    delete from document_page where patient_id = wanted;
    delete from document where patient_id = wanted;
    delete from job where patient_id = wanted;
    delete from request where patient_id = wanted;
    update stored_file set state = 'removing' where patient_id = wanted;
  end if;
  return (select case when outdated or count(*) > 0 then coalesce(array_agg(object_key), '{}') end
    from stored_file where patient_id = wanted and state = 'removing');
end $$;

-- Call with the files that are gone from disk. Returns whether the patient is gone too. A request made since then keeps them.
create function finish_removal(wanted uuid, files uuid[]) returns boolean language plpgsql security definer set search_path = public, pg_temp as $$
declare had_files boolean;
begin
  perform from patient where id = wanted and clinic_id = job_clinic() for update;
  if not found then return false; end if;
  delete from stored_file where patient_id = wanted and state = 'removing' and object_key = any (files);
  had_files := found;
  delete from patient where id = wanted and (had_files or is_outdated(wanted))
    and not exists (select from request where patient_id = wanted) and not exists (select from stored_file where patient_id = wanted);
  return found;
end $$;

-- Which of these names no row knows, in any clinic. With no files known at all, this is more likely the wrong database.
create function unknown_files(names uuid[]) returns setof uuid language sql stable security definer set search_path = public, pg_temp
begin atomic
  select name from unnest(names) name where exists (select from stored_file) and not exists (select from stored_file where object_key = name);
end;
revoke all on function is_outdated, removals_due, start_removal, finish_removal, unknown_files from public;
grant execute on function removals_due, start_removal, finish_removal, unknown_files to app_retention;

-- Queue. Jobs hold ids, never patient details.

grant select, insert on job to app_api, app_worker;
grant select on job to app_reader;
grant update (state, attempt, run_after, claim, lease_until, started_at, ended_at, time_used, error_code) on job to app_worker, app_reader;
alter table job enable row level security;
create policy staff_add on job for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am('specialist')));
create policy staff_read on job for select to app_api using (clinic_id = (select my_clinic()) and (select i_am('specialist', 'manager')));
create policy worker on job to app_worker using (kind <> 'read_document') with check (true);
create policy reader on job to app_reader using (kind = 'read_document');
grant select on ai_run to app_worker;

-- Checklists of the person's own clinic. Everyone signed in can read. Specialists and managers draft, a manager who did
-- not write any of it approves, and the worker adds policies and suggestions.

grant select on policy, policy_version, policy_check, checklist, checklist_version, checklist_item, checklist_suggestion to app_api, app_worker;
grant insert on policy_check to app_worker;
grant insert on policy_version to app_api, app_worker;
grant insert on policy, checklist to app_api;
grant insert on checklist_suggestion to app_api, app_worker;
grant insert on checklist_version, checklist_item to app_api;
grant update (order_codes) on checklist to app_api;
create policy manager_change on checklist for update to app_api
  using (clinic_id = (select my_clinic()) and (select i_am('manager'))) with check (clinic_id = (select my_clinic()));
grant update (state, effective_from, approved_by, approved_at, answer_days, approval_days, library_edition) on checklist_version to app_api;
grant update (section, title, wording, position, applies_to, rule, policy_version_id, policy_quote, retired) on checklist_item to app_api;
grant update (state, final_wording, decided_by, decided_at) on checklist_suggestion to app_api;
alter table checklist_version enable row level security;
alter table checklist_item enable row level security;
alter table checklist_suggestion enable row level security;
alter table policy enable row level security;
alter table policy_version enable row level security;
alter table policy_check enable row level security;
alter table checklist enable row level security;
do $$
declare t text;
begin
  foreach t in array array['policy', 'checklist', 'checklist_version'] loop
    execute format('create policy signed_in_read on %I for select to app_api using (clinic_id = (select my_clinic()))', t);
    execute format('create policy worker_read on %I for select to app_worker using (clinic_id = (select job_clinic()))', t);
  end loop;
end $$;
-- These follow the table they belong to, which shows only the person's own clinic.
create policy own_clinic on policy_version for select to app_api, app_worker using (policy_id in (select id from policy));
create policy own_clinic on policy_check for select to app_api, app_worker using (policy_id in (select id from policy));
create policy own_clinic on checklist_item for select to app_api, app_worker using (version_id in (select id from checklist_version));
create policy own_clinic on checklist_suggestion for select to app_api, app_worker using (version_id in (select id from checklist_version));
create policy worker_add on policy_version for insert to app_worker with check (policy_id in (select id from policy));
create policy worker_add on policy_check for insert to app_worker with check (policy_id in (select id from policy));
create policy editor_add on policy for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am('specialist', 'manager')));
create policy editor_add on policy_version for insert to app_api with check ((select i_am('specialist', 'manager')) and policy_id in (select id from policy));
create policy editor_add on checklist for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am('specialist', 'manager')));
create policy editor_add on checklist_version for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am('specialist', 'manager')) and state = 'draft' and created_by = (select my_id()));
create policy editor_send on checklist_version for update to app_api using (clinic_id = (select my_clinic()) and (select i_am('specialist', 'manager')) and state = 'draft') with check ((select i_am('specialist', 'manager')) and state in ('draft', 'in_review'));
create policy approver_decide on checklist_version for update to app_api using (clinic_id = (select my_clinic()) and (select i_am('manager')) and state = 'in_review')
  with check ((select i_am('manager')) and (state = 'draft' or (state = 'approved' and approved_by = (select my_id()))));

-- A version must be sent for review before approval, and nobody approves wording they wrote.
create function review_before_approval() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if new.state = 'approved' and old.state = 'draft' then
    raise exception 'send the checklist for review first' using errcode = 'restrict_violation';
  end if;
  if new.state <> 'draft' and not exists (select from checklist_item where version_id = new.id and not retired) then
    raise exception 'the checklist has no rules yet' using errcode = 'restrict_violation';
  end if;
  if new.state = 'approved' and (new.approved_by = any (new.editors) or exists (select from checklist_item where version_id = new.id and new.approved_by = any (editors))) then
    raise exception 'someone else must approve wording you wrote' using errcode = 'check_violation';
  end if;
  return new;
end $$;
create trigger review_before_approval before update on checklist_version for each row execute function review_before_approval();

-- Everyone who ever changed an item, so a later edit by someone else does not hide the first.
create function remember_editor() returns trigger language plpgsql as $$
begin
  if tg_op = 'UPDATE' then new.editors := old.editors; elsif my_id() is not null then new.editors := '{}'; end if;
  if my_id() is not null and not my_id() = any (new.editors) then new.editors := new.editors || my_id(); end if;
  return new;
end $$;
create trigger remember_editor before insert or update on checklist_item for each row execute function remember_editor();
create trigger remember_editor before update of answer_days, approval_days, library_edition on checklist_version for each row execute function remember_editor();

create policy editor_add on checklist_item for insert to app_api with check ((select i_am('specialist', 'manager'))
  and version_id in (select id from checklist_version) and policy_version_id in (select id from policy_version));
create policy editor_change on checklist_item for update to app_api using ((select i_am('specialist', 'manager')) and version_id in (select id from checklist_version))
  with check (policy_version_id in (select id from policy_version));
create policy editor_add on checklist_suggestion for insert to app_api with check ((select i_am('specialist', 'manager')) and made_by = 'person' and version_id in (select id from checklist_version));
create policy editor_change on checklist_suggestion for update to app_api using ((select i_am('specialist', 'manager')) and version_id in (select id from checklist_version)) with check (decided_by = (select my_id()));
create policy worker_add on checklist_suggestion for insert to app_worker with check (made_by = 'ai' and state = 'open' and version_id in (select id from checklist_version));


-- People. An administrator can add and switch off accounts, but can never set or read a password.

grant select (id, clinic_id, name, email, active) on app_user to app_api;
grant insert (id, clinic_id, name, email) on app_user to app_api;
grant insert on user_role to app_api;
grant update (name, active) on app_user to app_api;
grant select, delete on user_role to app_api;
grant select on clinic, instance to app_api, app_worker, app_reader;
alter table clinic enable row level security;
-- How long patient data is kept is as serious as who may see it, so both need the password again.
grant update (remind_after_days, keep_days) on clinic to app_api;
create policy admin_change on clinic for update to app_api
  using (id = (select my_clinic()) and (select i_am('administrator')) and (select just_confirmed())) with check (id = (select my_clinic()));
create policy own_clinic on clinic for select to app_api using (id = (select my_clinic()));
create policy job_clinic on clinic for select to app_worker, app_reader using (id = (select job_clinic()));
alter table app_user enable row level security;
alter table user_role enable row level security;
grant select, insert, delete on closed_day to app_api;
alter table closed_day enable row level security;
create policy same_clinic on closed_day for select to app_api using (clinic_id = (select my_clinic()));
create policy admin_add on closed_day for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am('administrator')));
create policy admin_remove on closed_day for delete to app_api using (clinic_id = (select my_clinic()) and (select i_am('administrator')));
create policy same_clinic on app_user for select to app_api using (clinic_id = (select my_clinic()));
create policy admin_add on app_user for insert to app_api with check (clinic_id = (select my_clinic()) and (select i_am('administrator')) and (select just_confirmed()));
create policy admin_change on app_user for update to app_api using (clinic_id = (select my_clinic()) and (select i_am('administrator')) and (select just_confirmed()));
create policy same_clinic on user_role for select to app_api using (user_id in (select id from app_user));
create policy admin_add on user_role for insert to app_api with check ((select i_am('administrator')) and (select just_confirmed()) and user_id <> (select my_id()) and user_id in (select id from app_user));
create policy admin_remove on user_role for delete to app_api using ((select i_am('administrator')) and (select just_confirmed()) and user_id <> (select my_id()) and user_id in (select id from app_user));

-- History. Add only, under your own name.
-- Specialists read the work on the one request they have open. Managers read everything in their clinic.
-- Administrators read sign-ins and account changes, which never point to a patient.

grant select on audit_event to app_api;
grant insert (clinic_id, actor_kind, actor_id, area, action, patient_id, source, target_kind, target_id, request_id, result, previous_hash, hash)
  on audit_event to app_api, app_worker, app_reader, app_retention;
alter table audit_event enable row level security;
alter table audit_event add constraint account_has_no_patient check (area <> 'account' or (patient_id is null and request_id is null));

create function open_request() returns uuid language sql stable
return nullif(current_setting('app.request_id', true), '')::uuid;

create function clinic_of(person uuid) returns uuid language sql stable security definer set search_path = public, pg_temp
begin atomic select clinic_id from app_user where id = person; end;
revoke all on function clinic_of from public;
grant execute on function clinic_of to app_api;

-- With nobody signed in, only failed sign-ins and link requests are written, to the clinic of the account they are about.
create policy add_own on audit_event for insert to app_api with check (
  (actor_kind = 'user' and actor_id = (select my_id()) and clinic_id = (select my_clinic()))
  or (actor_kind = 'system' and area = 'account' and actor_id is null and (select my_id()) is null
    and clinic_id is not distinct from clinic_of(target_id)
    and ((action = 'sign_in' and result <> 'ok') or action = 'password_link_asked')));
create policy specialist_read on audit_event for select to app_api
  using (clinic_id = (select my_clinic()) and area = 'request' and request_id = (select open_request()) and (select i_am('specialist')));
create policy manager_read on audit_event for select to app_api using (clinic_id = (select my_clinic()) and (select i_am('manager')));
create policy administrator_read on audit_event for select to app_api
  using (clinic_id = (select my_clinic()) and area = 'account' and (select i_am('administrator')));
create policy job_add on audit_event for insert to app_worker, app_reader, app_retention
  with check (actor_kind = 'job' and actor_id is null and (clinic_id is null or clinic_id = (select job_clinic())));

-- The newest hash in a clinic's chain. The lock makes entries join the chain one at a time, until the transaction ends.
create function history_tail(for_clinic uuid) returns table (hash bytea, at timestamptz)
language plpgsql volatile security definer set search_path = public, pg_temp as $$
begin
  perform pg_advisory_xact_lock(hashtextextended('history ' || coalesce(for_clinic::text, ''), 0));
  if for_clinic is null then
    return query select e.hash, now() from audit_event e where e.clinic_id is null order by e.id desc limit 1;
  else
    return query select e.hash, now() from audit_event e where e.clinic_id = for_clinic order by e.id desc limit 1;
  end if;
  if not found then return query select decode(repeat('00', 32), 'hex'), now(); end if;
end $$;
revoke all on function history_tail from public;
grant execute on function history_tail to app_api, app_worker, app_reader, app_retention;

-- A change cannot be saved without a history entry in the same transaction, in the name of whoever is signed in.
create function must_be_recorded() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if not exists (select from audit_event where tx = pg_current_xact_id() and (my_id() is null or actor_id = my_id())) then
    raise exception 'this change has no history entry' using errcode = 'integrity_constraint_violation';
  end if;
  return null;
end $$;

do $$
declare t text;
begin
  foreach t in array array['patient', 'request', 'stored_file', 'document', 'document_page', 'item_result', 'proof', 'doctor_question', 'doctor_question_item', 'package', 'submission', 'decision', 'closed_day', 'clinic',
    'checklist_version', 'checklist_item', 'checklist_suggestion', 'policy', 'policy_version', 'policy_check', 'checklist', 'job', 'ai_run', 'app_user', 'user_role'] loop
    execute format('create constraint trigger recorded after insert or update or delete on %I deferrable initially deferred
      for each row when (starts_with(current_user, ''app_'')) execute function must_be_recorded()', t);
  end loop;
end $$;

-- A new try is made by a function that runs as the owner, so it is checked for everyone too.
create constraint trigger recorded_try after insert on request deferrable initially deferred
  for each row when (new.previous_request_id is not null) execute function must_be_recorded();

-- Removal runs as the owner too.
create constraint trigger recorded_removal after delete on request deferrable initially deferred for each row execute function must_be_recorded();
create constraint trigger recorded_removal after delete on patient deferrable initially deferred for each row execute function must_be_recorded();

-- Sign-ins and passwords go through functions that run as the owner, so these are checked for everyone.
create constraint trigger recorded after insert or delete on session deferrable initially deferred for each row execute function must_be_recorded();
create constraint trigger recorded after insert or update on password_link deferrable initially deferred for each row execute function must_be_recorded();
create constraint trigger recorded_sign_in after update on app_user deferrable initially deferred
  for each row when (old.password_hash is distinct from new.password_hash or new.failed_sign_ins > old.failed_sign_ins) execute function must_be_recorded();
