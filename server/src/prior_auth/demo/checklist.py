"""The demo starts with the Botox checklist from the library, already approved."""

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

BOTOX = "medicare-j15-botox-chronic-migraine"
POLICY_TEXT = "Medicare's own text is not copied here. Read it at the address above."


def add_botox(
    conn: Connection[DictRow], library: Path, *, clinic: UUID, written_by: UUID, approved_by: UUID
) -> UUID:
    """Adds the first approved version and returns its id."""
    source: dict[str, Any] = json.loads((library / f"{BOTOX}.json").read_text())
    policy = source["policy"]
    policy_id, policy_version, checklist, version = (uuid4() for _ in range(4))
    conn.execute(
        "insert into policy (id, clinic_id, code, title, region) values (%s, %s, %s, %s, %s)",
        [policy_id, clinic, policy["code"], policy["title"], source["region"]],
    )
    conn.execute(
        """insert into policy_version
             (id, policy_id, label, effective_from, content, content_sha256, source_url)
           values (%s, %s, %s, %s, %s, %s, %s)""",
        [
            policy_version, policy_id, policy["label"], policy["effective_from"], POLICY_TEXT,
            hashlib.sha256(POLICY_TEXT.encode()).digest(), policy["source_url"],
        ],
    )  # fmt: skip
    conn.execute(
        """insert into checklist (id, clinic_id, treatment, region, name, payer, policy_id, library_id)
           values (%s, %s, %s, %s, %s, %s, %s, %s)""",
        [
            checklist, clinic, "botox_chronic_migraine", source["region"], source["name"],
            source["payer"], policy_id, BOTOX,
        ],
    )  # fmt: skip
    conn.execute(
        """insert into checklist_version
             (id, checklist_id, clinic_id, number, library_edition, answer_days, approval_days, created_by)
           values (%s, %s, %s, 1, 1, %s, %s, %s)""",
        [version, checklist, clinic, source["answer_days"], source["approval_days"], written_by],
    )
    conn.cursor().executemany(
        """insert into checklist_item (version_id, item_key, position, section, title, wording, applies_to, rule,
             policy_version_id, editors) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        [
            (
                version, item["key"], number, item["section"], item["title"], item["wording"], item["applies_to"],
                Jsonb({"source": item["source"], "library": True, "check": item.get("check")}), policy_version, [written_by],
            )
            for number, item in enumerate(source["rules"], 1)
        ],
    )  # fmt: skip
    conn.execute("update checklist_version set state = 'in_review' where id = %s", [version])
    conn.execute(
        """update checklist_version
           set state = 'approved', approved_by = %s, approved_at = now(), effective_from = %s
           where id = %s""",
        [approved_by, date.fromisoformat(policy["effective_from"]), version],
    )
    return version
