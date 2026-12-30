"""A made-up policy that changed, so the whole update can be tried without the internet or an AI."""

import hashlib
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

ADDRESS = "https://example.com/made-up-policy"
CODE, TITLE = "DEMO-1", "Facet joint procedures (made up)"
NAME, TREATMENT = "Facet joint denervation", "facet_joint_denervation"

RULES = (
    ("pain_length", "Diagnosis", "How long the pain has lasted", "Pain for at least 3 months, with a disability score at the start", "first"),
    ("care_tried", "Treatment so far", "Care tried first", "Physical therapy or other care tried, without enough benefit", "first"),
    ("test_blocks", "Treatment so far", "Result of the test blocks", "Two test blocks, each with at least 80% relief", "first"),
    ("relief", "Result of the last round", "Relief after the last treatment", "Repeat treatment at the same site: at least 50% better pain or movement, either one lasting at least 6 months", "repeat"),
)  # fmt: skip

START = (
    "This is a made-up policy for the demo. Pain has lasted at least three months and is measured with a disability "
    "score at the start. Other care was tried and did not help enough. Two test blocks each gave at least 80% relief. "
)
OLD = (
    "A repeat treatment at the same site is covered after at least 50% improvement in pain or better ability to move, "
    "measured on the same scale, for at least six months. "
)
NEW = (
    "A repeat treatment at the same site is covered after at least 50% improvement in pain for at least six months, "
    "or better ability to move, measured on the same scale. "
)
END = "No more than two sessions for each part of the spine in 12 months. Revision History Information "
OLD_NOTE = "Version 1: first version."
NEW_NOTE = f"Version 2: removed the six months for repeat treatments. {OLD_NOTE}"

WORDING = "Repeat treatment at the same site: at least 50% better pain for at least 6 months, or better movement on the same scale"
QUOTE = "at least 50% improvement in pain for at least six months"


def add_policy_change(
    conn: Connection[DictRow], *, clinic: UUID, written_by: UUID, approved_by: UUID
) -> None:
    now = datetime.now(UTC)
    policy, checklist, version = uuid4(), uuid4(), uuid4()
    conn.execute(
        "insert into policy (id, clinic_id, code, title, region) values (%s, %s, %s, %s, 'J15')",
        [policy, clinic, CODE, TITLE],
    )
    before = _add_text(
        conn, policy, "1", date(2026, 1, 1), START + OLD + END + OLD_NOTE, now - timedelta(days=30)
    )
    conn.execute(
        """insert into checklist (id, clinic_id, treatment, region, name, payer, policy_id)
           values (%s, %s, %s, 'J15', %s, 'Medicare', %s)""",
        [checklist, clinic, TREATMENT, NAME, policy],
    )
    conn.execute(
        """insert into checklist_version (id, checklist_id, clinic_id, number, answer_days, approval_days, created_by)
           values (%s, %s, %s, 1, 7, 120, %s)""",
        [version, checklist, clinic, written_by],
    )
    for position, (key, section, title, wording, applies_to) in enumerate(RULES, 1):
        conn.execute(
            """insert into checklist_item (version_id, item_key, position, section, title, wording, applies_to,
                 rule, policy_version_id, editors) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                version, key, position, section, title, wording, applies_to,
                Jsonb({"source": "policy"}), before, [written_by],
            ],
        )  # fmt: skip
    conn.execute("update checklist_version set state = 'in_review' where id = %s", [version])
    conn.execute(
        """update checklist_version set state = 'approved', approved_by = %s, approved_at = now(),
             effective_from = '2026-01-01' where id = %s""",
        [approved_by, version],
    )
    after = _add_text(conn, policy, "2", date(2026, 12, 1), START + NEW + END + NEW_NOTE, now)
    conn.execute(
        """insert into policy_check (policy_id, checked_at, outcome, new_version_id)
           values (%s, %s, 'changed', %s)""",
        [policy, now, after],
    )
    conn.execute(
        """insert into checklist_suggestion
             (version_id, policy_version_id, made_by, action, item_key, suggested_wording, policy_quote)
           values (%s, %s, 'ai', 'edit', 'relief', %s, %s)""",
        [version, after, WORDING, QUOTE],
    )


def _add_text(
    conn: Connection[DictRow], policy: UUID, label: str, starts: date, content: str, at: datetime
) -> UUID:
    version = uuid4()
    conn.execute(
        """insert into policy_version
             (id, policy_id, label, effective_from, content, content_sha256, source_url, fetched_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s)""",
        [
            version, policy, label, starts, content, hashlib.sha256(content.encode()).digest(),
            ADDRESS, at,
        ],
    )  # fmt: skip
    return version
