# Security and compliance

Prior Authorization is **designed around the HIPAA Privacy and Security Rules**. This document covers its safeguards, access model, and audit trail, and what a live deployment would add.

## HIPAA safeguards

HIPAA protects patient information, known as protected health information (PHI). The table shows how the design addresses its main technical requirements.

| Safeguard | In this app | Reference |
|---|---|---|
| **Minimum necessary** | Each role sees only what its work requires | [164.502(b)](https://www.law.cornell.edu/cfr/text/45/164.502) |
| **Access control** | Role-based access, enforced by the API and again by the database | [164.312(a)](https://www.law.cornell.edu/cfr/text/45/164.312) |
| **Unique user identification** | An individual account for every user | [164.312(a)](https://www.law.cornell.edu/cfr/text/45/164.312) |
| **Automatic logoff** | Sessions end after 15 minutes of inactivity | [164.312(a)](https://www.law.cornell.edu/cfr/text/45/164.312) |
| **Encryption** | Stored files are encrypted with AES-256-GCM | [164.312(a)](https://www.law.cornell.edu/cfr/text/45/164.312) |
| **Audit controls** | A tamper-evident audit trail of access and changes | [164.312(b)](https://www.law.cornell.edu/cfr/text/45/164.312) |
| **Integrity** | Submitted packages and approved checklists are locked | [164.312(c)](https://www.law.cornell.edu/cfr/text/45/164.312) |
| **Activity review** | Managers can review and export their clinic's activity | [164.308(a)](https://www.law.cornell.edu/cfr/text/45/164.308) |

Safeguards that depend on the live environment, such as emergency access and HTTPS, are listed under [production readiness](#production-readiness).

## Role-based access

| | Authorization Specialist | Authorization Manager | System Administrator |
|---|---|---|---|
| **Patient requests** | View and decide | View and assign | No access |
| **Checklists** | Edit | Edit, and approve others' changes | View |
| **Users and settings** | No access | No access | Manage, with password confirmation |
| **Activity log** | The open request | The whole clinic, with export | Account activity only |

One person can be both specialist and manager. Administrators cannot hold another role, which keeps account management separate from patient information.

### System components

Each component also has only the access it needs.

| Component | Can | Cannot |
|---|---|---|
| **API** | Act for the signed-in user | Exceed that user's access |
| **Worker and searcher** | Save records and suggest proof | Confirm a finding |
| **Reader** | Read incoming files and save their text | See requests or checklists |
| **Parser** | Open the file it is given | Reach the network, the database, or any credentials |
| **Clean-up** | Request deletion of data past the retention period | Delete newer data |

## Audit trail

The audit trail records **who** did **what**, **when**, from which address, for which patient, and with what result. It covers viewing, searching, printing, and exporting as well as changes, and includes refused attempts.

- **Complete.** A change and its audit entry are saved together. Without the entry, the database refuses the change.
- **Append-only.** No login can edit or delete an entry.
- **Tamper-evident.** Each entry is sealed with a keyed hash that includes the entry before it. The key is kept outside the database, so an edited or removed entry breaks the chain.
- **No clinical details.** Entries hold ids only.

To verify the audit trail, run:

```
docker compose run --rm migrate prior-auth check-history
```

The command reports changes and gaps, and prints the latest hash. Store that hash in a separate place and pass it with `--seen` on the next run, to detect whether the most recent entries were removed.

Technical logs are kept separately and contain no patient details.

## Account security

- **Passwords** need at least 15 characters, and common ones are refused. Following [NIST guidance](https://pages.nist.gov/800-63-4/sp800-63b.html), there are no forced symbols or expiry dates.
- **Failed sign-ins** pause the account after 5 attempts, for longer each time.
- **Password links** work once. They expire after 30 minutes, or 24 hours for a new account.
- **Sessions** also end after 12 hours, after a password change, and when an account is deactivated.
- **Administrators cannot access another user's account.** They can only send a password link to that user's own email address, which they cannot change.

## Patient data protection

- **Files** are encrypted and stored under random names. The key is kept outside the database.
- **Incoming files** are opened in an isolated component. A page that names another patient is set aside.
- **The AI model** runs on the clinic's own network. Public addresses are refused.
- **EHR access** is read-only, and connections to other computers require HTTPS.
- **The EHR connection** is set up by an administrator, with their password. New settings are used only after a test, which keeps nothing it reads.
- **The EHR's private key** is created by the app and stored encrypted. It is never shown, and the web API cannot read it back from the database.
- **EHR addresses** inside the clinic's network are refused unless the server's owner lists them in `EHR_HOSTS`.
- **After a change of EHR**, every patient is matched again by record number, name, and birth date, because the same ID can belong to someone else in another EHR.
- **Web addresses, tab titles, and error messages** never show a name, date of birth, or record number.
- **Retention** is set by each clinic. Patient data past that period is deleted, and the audit trail stays, without names.

## Security testing

Automated tests try to bypass these controls. They query the database directly as each role, alter audit entries, swap encrypted files, reuse password links, and send requests from another website.

## Production readiness

The app has been tested only with synthetic data. A live deployment would add:

| Area | What is needed |
|---|---|
| **Agreements** | A contract and a business associate agreement (BAA) with the provider |
| **Risk** | A formal HIPAA risk analysis and an independent security test |
| **Sign-in** | Single sign-on with multi-factor authentication, and limits on sign-in attempts per network |
| **Emergency access** | A documented procedure, as HIPAA requires |
| **Encryption** | HTTPS for the app, and an encrypted disk for the database |
| **Email** | A production mail service in place of Mailpit |
| **Backups** | Tested backups of the database, files, and keys, restored together |
| **Monitoring** | A daily audit trail check with its result stored separately, and a regular review of new accounts |
| **AI accuracy** | An evaluation on the provider's own clinical notes |
