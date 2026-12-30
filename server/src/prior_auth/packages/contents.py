"""What goes into a package: the request, the confirmed answers and only the pages that prove them."""

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from prior_auth.db import Conn

REQUEST = """
select p.name, p.born, p.mrn, c.name as clinic, r.round, r.planned_on, k.name as treatment, k.payer,
  k.region, o.code as policy, v.number as checklist, r.previous_request_id is not null as is_retry,
  (select d.tracking_number from decision d where d.request_id = r.previous_request_id) as earlier_number
from request r
join patient p on p.id = r.patient_id
join clinic c on c.id = r.clinic_id
join checklist_version v on v.id = r.checklist_version_id
join checklist k on k.id = v.checklist_id
join policy o on o.id = k.policy_id
where r.id = %s
"""

ANSWERS = """
select i.title, i.wording, r.status, r.settle_note as reason, r.settled_at,
  coalesce(p.found, '[]') as proofs
from item_result r
join checklist_item i on i.id = r.item_id
left join lateral (
  select jsonb_agg(jsonb_build_object('document', p.document_id, 'page', p.page_number,
    'value', p.value ->> 'text', 'usable', d.usable, 'signed', d.signed) order by p.id) as found
  from proof p left join document d on d.id = p.document_id
  where p.request_id = r.request_id and p.item_id = r.item_id and p.state = 'accepted'
) p on true
where r.request_id = %s
order by i.position
"""

PAGES = """
select d.id as document, g.number, d.title, d.source, d.written_on, d.author, d.signed, g.body, f.object_key,
  f.key_name, f.sha256
from document d
join document_page g on g.document_id = d.id
left join stored_file f on f.id = g.image_file_id and f.state = 'ready'
where d.usable = 'yes' and g.cleared and exists (
  select from proof p join item_result r on r.request_id = p.request_id and r.item_id = p.item_id
  where p.request_id = %s and p.state = 'accepted' and r.status = 'found' and r.settled_by is not null
    and p.document_id = d.id and p.page_number = g.number
)
order by d.written_on desc nulls last, d.id, g.number
"""


@dataclass(frozen=True, slots=True)
class Contents:
    request: dict[str, Any]
    answers: list[dict[str, Any]]

    @property
    def fingerprint(self) -> bytes:
        """Changes when anything in the package would, so an old package is never sent by mistake."""
        text = json.dumps([self.request, self.answers], sort_keys=True, default=str)
        return hashlib.sha256(text.encode()).digest()


def contents(conn: Conn, request_id: UUID) -> Contents | None:
    request = conn.execute(REQUEST, [request_id]).fetchone()
    if not request:
        return None
    return Contents(request, conn.execute(ANSWERS, [request_id]).fetchall())


def package_of(conn: Conn, request_id: UUID) -> dict[str, Any] | None:
    """The newest package, and whether it still says what the checklist says."""
    found = conn.execute(
        """select p.id, p.number, p.pages, p.outline, p.built_at, u.name as built_by, p.fingerprint
           from package p join app_user u on u.id = p.built_by
           where p.request_id = %s order by p.number desc limit 1""",
        [request_id],
    ).fetchone()
    if not found:
        return None
    sent = conn.execute("select from submission where request_id = %s", [request_id]).fetchone()
    now = None if sent else contents(conn, request_id)
    seal = found.pop("fingerprint")
    return found | {"current": now is None or now.fingerprint == seal}
