-- Rules the database enforces itself

create function refuse_change() returns trigger language plpgsql as $$
begin raise exception '% rows cannot be changed or removed', tg_table_name using errcode = 'restrict_violation'; end $$;

create trigger fixed before update or delete on audit_event for each row execute function refuse_change();
create trigger never_emptied before truncate on audit_event execute function refuse_change();
create trigger fixed before update or delete on policy_version for each row execute function refuse_change();
create trigger fixed before update on package for each row execute function refuse_change();
create trigger fixed before update or delete on instance for each row execute function refuse_change();
create trigger fixed before update or delete on checklist_version for each row when (old.state = 'approved') execute function refuse_change();

-- Items can change only while the version is a draft.
create function refuse_item_change() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if exists (select from checklist_version where state <> 'draft' and id in (old.version_id, new.version_id)) then
    raise exception 'items can change only in a draft checklist' using errcode = 'restrict_violation';
  end if;
  return coalesce(new, old);
end $$;
create trigger fixed before insert or update or delete on checklist_item for each row execute function refuse_item_change();

create function working_days(from_day date, to_day date, for_clinic uuid) returns bigint language sql stable strict
return (select count(*) from generate_series(from_day + 1, to_day, interval '1 day') d
  where extract(isodow from d) < 6 and not exists (select from closed_day c where c.clinic_id = for_clinic and c.day = d::date));

-- Proof can only come from a page that carries the patient's own name and birth date.
create function only_checked_pages() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if new.document_id is not null and new.state <> 'rejected' and not exists (
    select from document d join document_page p on p.document_id = d.id
    where d.id = new.document_id and p.number = new.page_number and d.usable = 'yes' and p.cleared
  ) then
    raise exception 'this page has not passed its checks' using errcode = 'restrict_violation';
  end if;
  return new;
end $$;
create trigger only_checked_pages before insert or update on proof for each row execute function only_checked_pages();

create trigger fixed_limits before update on checklist_version for each row
  when (old.state <> 'draft' and (old.answer_days, old.approval_days, old.library_edition) is distinct from (new.answer_days, new.approval_days, new.library_edition)) execute function refuse_change();

-- How long an approval lasts comes from the checklist the request was made with, never from the person recording it.
create function set_last_valid_day() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  new.last_valid_day := null;
  if new.outcome in ('approved', 'partly_approved') then
    select new.decided_on + v.approval_days - 1 into new.last_valid_day
      from request r join checklist_version v on v.id = r.checklist_version_id where r.id = new.request_id;
    if new.last_valid_day is null then raise exception 'the request has no checklist' using errcode = 'restrict_violation'; end if;
  end if;
  return new;
end $$;
create trigger set_last_valid_day before insert or update on decision for each row execute function set_last_valid_day();

-- An item is settled only by an accepted finding from a signed page or a coded record, or by a reason why it does not apply.
create function settling_needs_proof() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if new.status = 'not_needed' and coalesce(trim(new.settle_note), '') <> '' then return new; end if;
  if new.status = 'found' and exists (
    select from proof p left join document d on d.id = p.document_id
    where p.request_id = new.request_id and p.item_id = new.item_id and p.state = 'accepted' and (p.document_id is null or d.signed = 'yes')
  ) then return new; end if;
  raise exception 'this item has no signed proof yet' using errcode = 'restrict_violation';
end $$;
create trigger settling_needs_proof before insert or update on item_result for each row when (new.settled_by is not null) execute function settling_needs_proof();

-- A package is built when every item is settled, the newest one is sent, and an answer comes only after that.
-- These rules look at what was really saved, never only at the status, because the application can change the status.
create function all_settled(wanted uuid) returns boolean language sql stable security definer set search_path = public, pg_temp
return exists (select from item_result where request_id = wanted)
  and not exists (select from item_result where request_id = wanted and settled_by is null and status <> 'not_needed');
revoke all on function all_settled from public;

create function in_order() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
declare now_at text := (select status from request where id = new.request_id);
begin
  if now_at is distinct from (case tg_table_name when 'decision' then 'sent' else 'ready' end) or not all_settled(new.request_id) then
    raise exception 'this step does not come next' using errcode = 'restrict_violation';
  end if;
  if tg_table_name = 'submission' and exists (
    select from package p join package chosen on chosen.id = (to_jsonb(new) ->> 'package_id')::uuid
    where p.request_id = new.request_id and p.number > chosen.number
  ) then
    raise exception 'there is a newer package' using errcode = 'restrict_violation';
  end if;
  return new;
end $$;
create trigger in_order before insert on package for each row when (starts_with(current_user, 'app_')) execute function in_order();
create trigger in_order before insert on submission for each row when (starts_with(current_user, 'app_')) execute function in_order();
create trigger in_order before insert on decision for each row when (starts_with(current_user, 'app_')) execute function in_order();

create function status_follows_work() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
declare
  was_sent boolean := exists (select from submission where request_id = new.id);
  answer text := (select outcome from decision where request_id = new.id);
begin
  if old.status = 'closed' or not (case
    when new.status = 'closed' then true
    when new.status = 'sent' then was_sent and answer is null
    when new.status in ('approved', 'partly_approved', 'not_approved', 'rejected') then answer is not distinct from new.status
    when new.status = 'ready' then not was_sent and all_settled(new.id)
    else not was_sent
  end) then
    raise exception 'the request cannot move to this status' using errcode = 'restrict_violation';
  end if;
  return new;
end $$;
create trigger status_follows_work before update on request for each row
  when (starts_with(current_user, 'app_') and old.status is distinct from new.status) execute function status_follows_work();

-- What was sent stays as it was sent.
create function set_closed_at() returns trigger language plpgsql as $$
begin new.closed_at := now(); return new; end $$;
create trigger set_closed_at before update on request for each row
  when (new.status = 'closed' and old.status <> 'closed') execute function set_closed_at();

-- The worker closes a request only when its approval has run out.
create function closed_by_worker() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if not exists (select from decision where request_id = new.id and last_valid_day < current_date) then
    raise exception 'only a person can close this request' using errcode = 'restrict_violation';
  end if;
  return new;
end $$;
create trigger closed_by_worker before update on request for each row
  when (current_user = 'app_worker' and new.status = 'closed') execute function closed_by_worker();

create function sent_is_locked() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if exists (select from submission where request_id = new.request_id) or (select status from request where id = new.request_id) = 'closed' then
    raise exception 'this request was sent and can no longer change' using errcode = 'restrict_violation';
  end if;
  return new;
end $$;
do $$
declare t text;
begin
  foreach t in array array['item_result', 'proof', 'doctor_question', 'doctor_question_item'] loop
    execute format('create trigger sent_is_locked before insert or update on %I for each row when (starts_with(current_user, ''app_'')) execute function sent_is_locked()', t);
  end loop;
end $$;
