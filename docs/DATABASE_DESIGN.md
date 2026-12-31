# Database design

PostgreSQL stores the data and enforces the rules that protect it. The SQL is in [server/migrations/sql](../server/migrations/sql).

## Two layers of checks

The API checks every action first. The database then checks it independently, so a mistake in the API cannot bypass the rules that matter most.

For each action:

1. The API opens a transaction and identifies the signed-in user.
2. The database looks up that person's clinic and roles itself.
3. It hides rows the user may not see and refuses changes they may not make.
4. The change and its audit entry are saved together, or not at all.

## Why plain SQL

The app uses psycopg 3 and plain SQL instead of an ORM. Access rules and integrity checks live in PostgreSQL, so the queries that touch patient data stay visible and easy to review. Alembic runs the SQL files that create and update the tables.

The cost is more code for simple reads and writes, and a wrong column name is caught by the tests, not by type checking.

## Data model

![Rules hold policies and versioned checklists. A patient has requests and documents. A request has item results, proof, doctor questions, packages, one submission and one decision.](media/database.svg)

The schema has 31 tables in seven groups. The diagram shows key columns only.

| Group | Tables | What they hold |
|---|---|---|
| **People** | `clinic`, `closed_day`, `app_user`, `user_role`, `session`, `password_link` | Clinics, users, roles, and sessions |
| **EHR** | `ehr_connection`, `ehr_key` | Each clinic's connection to its EHR, and the sealed keys for signing in |
| **Rules** | `policy`, `policy_version`, `policy_check`, `checklist`, `checklist_version`, `checklist_item`, `checklist_suggestion` | Payer policies and checklists, with every version |
| **Records** | `patient`, `stored_file`, `document`, `document_page` | Patients and their documents |
| **Requests** | `request`, `item_result`, `proof`, `doctor_question`, `doctor_question_item`, `package`, `submission`, `decision` | Each request, from the first search to the payer's decision |
| **Background work** | `job`, `ai_run` | Queued jobs, and the AI model behind each result |
| **System** | `audit_event`, `instance` | The audit trail, and whether this is a demo |

### Relationships

- A `policy` has many versions. A `checklist` follows one policy and also has many versions, each with its own items.
- A `patient` has many requests and many documents. A `document` has many pages.
- A `request` keeps the `checklist_version` it started with. It has one `item_result` for each checklist item.
- A `proof` joins an `item_result` to the exact `document_page` it came from.
- A `request` can have several packages. One is sent, and gets one `submission` and one `decision`.
- A resubmission is a new `request` that points to the original.

## Design decisions

| Decision | Reason |
|---|---|
| **Foreign keys include the clinic and patient** | Proof, page, and request must belong to the same patient. The database refuses anything else. |
| **Approved versions never change** | Past requests can always be explained by the version they used |
| **Rules are stored as data** | Clinics can add treatments without a software release |
| **The database works out when an approval ends** | The date comes from the checklist, which prevents typing errors |
| **Password links are stored only as a hash** | Reading the table does not reveal a working link |
| **EHR settings never change in place** | New settings are a new row, used only after their test. The earlier row shows what was used before. |
| **Files stay outside the database** | The table holds a random name and a checksum, and the file itself is encrypted |

## Rules the database enforces

| Rule | Enforcement |
|---|---|
| Clinics are fully separated | Row-level security on every table with clinic data |
| A person settles every item | Requires the id of the signed-in user |
| Only verified pages count as proof | Proof is refused until its page passes the patient check |
| Steps happen in order | No package before all items are settled, and no decision before submission |
| Submitted requests are locked | Answers, proof, and package can no longer change |
| Managers cannot approve their own wording | Every editor of a draft is recorded |
| Users cannot change their own roles | Refused, including for administrators |
| Every change is audited | Verified when the transaction is saved |
| Audit entries cannot be edited or deleted | Refused for every login, including the table owner |

## Database logins

Each component signs in with its own limited account.

| Login | Can | Cannot |
|---|---|---|
| `app_api` | Act for the signed-in user | List password hashes, delete patients, change audit entries |
| `app_worker` | Save records and suggest proof, one clinic at a time | Accept proof, record decisions |
| `app_reader` | Read an incoming file and save its text | See requests, list patients |
| `app_retention` | Request deletion of patients past the retention period | Delete newer records, or read checklists |

The worker and the searcher share `app_worker`. The parser has no login at all.

For how the audit trail is protected, see [Security and compliance](SECURITY_AND_COMPLIANCE.md#audit-trail).
