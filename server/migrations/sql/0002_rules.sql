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

-- Proof can only come from a page that passed the name and birth date check.
create function only_checked_pages() returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if new.document_id is not null and new.state <> 'rejected' and (select usable from document where id = new.document_id) <> 'yes' then
    raise exception 'this file has not passed its checks' using errcode = 'restrict_violation';
  end if;
  return new;
end $$;
create trigger only_checked_pages before insert or update on proof for each row execute function only_checked_pages();
