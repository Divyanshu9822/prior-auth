# Architecture

System components, the path of patient data, and the reasons behind the design.

## System components

![A browser talks to the web server and the API. A worker reads the EHR and policy pages, a searcher asks the local AI model, and a reader hands unknown files to a parser with no network. All but the web server and parser use PostgreSQL.](media/architecture.svg)

| Component | Responsibility | Technology |
|---|---|---|
| **Web server** | Serves the screens and passes calls to the API | Caddy, React, TypeScript |
| **API** | Verifies the user and their role, then carries out the action | Python, FastAPI |
| **Worker** | Finds orders, retrieves records, and monitors policy pages | Python |
| **Searcher** | Asks the AI model for proof and verifies every quote | Python |
| **Reader** | Confirms that each page belongs to the right patient | Python |
| **Parser** | Opens incoming files and extracts text from scans | RapidOCR, pypdfium2 |
| **PostgreSQL** | Stores the data, access rules, audit trail, and job queue | PostgreSQL |
| **Stored files** | Scans, page pictures and packages, encrypted | A Docker volume |

Two supporting components are not shown. A **clean-up** service applies the clinic's data retention rule. **Mailpit** captures password emails locally, so no real email is sent.

## Isolation by design

Each component has only the access its job requires, so a problem in one does not spread to the others.

- **Incoming files are opened in isolation.** A PDF or scan can carry harmful content, so the parser has no network, no credentials, and no access to stored files.
- **Only two components can connect to outside systems.** The worker reaches the EHR and policy pages. The searcher reaches the AI model. The API and the database cannot, so even the **Test connection** button asks the worker.
- **Long tasks run in the background.** Reading a record can take minutes, and users keep working in the meantime.
- **AI search runs separately from EHR work.** One long record never delays new orders.

## Patient data flow

![Records and uploads are stored, opened by the parser and checked for the right patient. Pages that do not match are set aside. The searcher asks the local AI model about the rest, and only the package leaves the server.](media/patient-data.svg)

1. **Records arrive** from the EHR or a manual upload, and are encrypted and stored.
2. **The parser extracts the text.** Scanned pages are processed on the clinic's own server.
3. **The reader verifies the patient** by name and date of birth. A page that does not match is set aside.
4. **The searcher sends verified pages** to the local AI model.
5. **Only the package leaves the system,** when the authorization team downloads and submits it.

The app only reads public policy pages from Medicare's site. It never sends patient information there.

## Design principles

Three principles shaped the system. Each one has a cost, and the cost was accepted on purpose.

### Patient data stays under the clinic's control

The AI model runs on the clinic's own hardware, so records are never sent to an outside AI service. The database itself decides who can see each row, so a mistake in the API does not expose another clinic's patients.

**The cost:** a local model is slower and less capable than the largest cloud models, and access rules in the database take more SQL to write and test.

### AI suggests, people decide

The AI only finds passages in the record. Code checks each quote against the page, a specialist confirms it, and a person submits the package. EHR access is read-only, so the medical record stays with the doctor.

**The cost:** two steps stay manual. The team copies questions into the EHR and submits each package.

### A clinic can run and change it

Checklists are data, so a clinic can add a treatment without a software release. Background jobs wait in a PostgreSQL table, so there is no separate queue service to operate.

**The cost:** a new type of rule still needs code, and the job queue is sized for clinics, not for millions of jobs an hour.

## Demo and live modes

| | Demo | Live |
|---|---|---|
| Start with | `compose.demo.yaml` | `compose.yaml` |
| Data | A made-up clinic | Empty |
| EHR and AI model | Simulated, with prepared answers | The clinic's own, both optional |
| Database, files, keys, and accounts | Separate | Separate |

The mode is set once, when the database is created. If the settings and the database do not match, the API will not start.

## Repository layout

```
server/   API, background work, database updates and tests
ui/       screens and browser tests
library/  ready-made checklists
docs/     these documents
```
