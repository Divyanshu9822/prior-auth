"""The work list. One query for the rows and one for the tab counts, both over open requests only."""

from datetime import date
from typing import Any, Literal
from uuid import UUID

from prior_auth.db import Conn

type View = Literal["todo", "waiting", "approved", "all"]

PAGE = 50
ANSWER_DAYS = 7  # Medicare answers within 7 days
REMIND_AFTER = 2  # working days

# status is how far a request got. The view adds what matters today: a late approval or a due reminder.
OPEN = """
with open_request as (
  select r.id, r.status, r.treatment, r.region, r.round, r.planned_on, r.assigned_to, r.version,
    r.previous_request_id is not null as is_retry,
    p.name, p.born, p.mrn, s.sent_on, d.last_valid_day,
    r.status in ('approved', 'partly_approved') and r.planned_on > d.last_valid_day as ends_too_early,
    q.waited, coalesce(q.waited >= %(remind_after)s, false) as remind
  from request r
  join patient p on p.id = r.patient_id
  left join submission s on s.request_id = r.id
  left join decision d on d.request_id = r.id
  left join lateral (
    select working_days(min(n.copied_at at time zone c.time_zone)::date, %(today)s, r.clinic_id) as waited
    from doctor_question_item i
    join doctor_question n on n.id = i.question_id
    join clinic c on c.id = r.clinic_id
    where r.status = 'waiting_for_doctor' and i.request_id = r.id and i.outcome = 'waiting'
  ) q on true
  where r.status <> 'closed'
    and (%(owner)s::uuid is null or r.assigned_to = %(owner)s)
    and (%(name)s::text is null or p.name ilike %(name)s or p.mrn like %(name)s or p.born = %(born)s)
), work as (
  select *,
    case
      when status in ('approved', 'partly_approved') and not ends_too_early then 'approved'
      when status = 'sent' or (status = 'waiting_for_doctor' and not remind) then 'waiting'
      else 'todo'
    end as view,
    case
      when ends_too_early then date '0001-01-01'
      when status = 'sent' then sent_on + %(answer_days)s
      when status in ('approved', 'partly_approved') then planned_on + 36500
      else planned_on - %(answer_days)s
    end as due
  from open_request
)
"""

ROWS = """
select w.*, coalesce(k.name, w.treatment) as treatment_name, o.name as owner, i.missing, i.unclear, i.not_met, i.to_confirm, i.with_doctor
from (
  select * from work
  where (%(view)s = 'all' or view = %(view)s)
    and (%(after_id)s::uuid is null or (due, id) > (%(after_due)s::date, %(after_id)s))
  order by due, id limit %(limit)s
) w
left join app_user o on o.id = w.assigned_to
left join checklist k on k.treatment = w.treatment and k.region = w.region
cross join lateral (
  select
    count(*) filter (where r.status = 'missing' and not asked) as missing,
    count(*) filter (where r.status in ('unclear', 'could_not_check') and not asked) as unclear,
    count(*) filter (where r.status = 'not_met' and not asked) as not_met,
    count(*) filter (where r.status = 'found' and not asked) as to_confirm,
    count(*) filter (where asked) as with_doctor
  from item_result r
  cross join lateral (
    select exists (
      select from doctor_question_item q
      where q.request_id = r.request_id and q.item_id = r.item_id and q.outcome = 'waiting'
    ) as asked
  ) a
  where r.request_id = w.id and r.settled_by is null and r.status <> 'not_needed'
) i
order by w.due, w.id
"""

COUNTS = "select view, count(*) as n from work group by view"


def escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def read_date(text: str) -> date | None:
    for parts in (text.split("-"), text.split("/")[2:] + text.split("/")[:2]):
        try:
            year, month, day = (int(part) for part in parts)
            return date(year, month, day)
        except ValueError:
            continue
    return None


def find_work(
    conn: Conn,
    *,
    today: date,
    view: View,
    owner: UUID | None,
    search: str | None,
    after: tuple[date, UUID] | None,
) -> dict[str, Any]:
    values = {
        "today": today,
        "view": view,
        "owner": owner,
        "name": f"%{escape_like(search)}%" if search else None,
        "born": read_date(search) if search else None,
        "answer_days": ANSWER_DAYS,
        "remind_after": REMIND_AFTER,
        "after_due": after[0] if after else None,
        "after_id": after[1] if after else None,
        "limit": PAGE + 1,
    }
    rows = conn.execute(OPEN + ROWS, values).fetchall()
    counts = {row["view"]: row["n"] for row in conn.execute(OPEN + COUNTS, values)}
    more = len(rows) > PAGE
    rows = rows[:PAGE]
    return {
        "requests": [{k: v for k, v in row.items() if k != "due"} for row in rows],
        "counts": {name: counts.get(name, 0) for name in ("todo", "waiting", "approved")},
        "next": {"due": rows[-1]["due"], "id": rows[-1]["id"]} if more else None,
    }
