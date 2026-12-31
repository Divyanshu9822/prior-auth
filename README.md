# Prior Authorization

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

**Helps US healthcare providers prepare complete prior authorization requests, with proof for every payer requirement.**

https://github.com/user-attachments/assets/12b2a16a-6a12-40a5-a7c1-7a35e59a9607

Many treatments need approval from Medicare or another payer before they are given. To get it, a provider must show that the patient's record meets the payer's coverage criteria. Finding that proof is slow, and one missing detail can delay care.

Prior Authorization turns a payer's policy into a checklist, uses a local AI model to find supporting documentation in the patient's record, and flags gaps before the request is submitted. The provider's authorization team reviews every finding and stays in control of what is sent.

## How the provider workflow changes

![Today, the authorization team reads the policy, searches the record, looks for gaps and fills in the form by hand. With the app, a local AI model finds the proof, the team reviews each item, missing details become a question for the doctor, and the app builds the package.](docs/media/today-and-with-the-app.svg)

## Features

- **Order detection.** Finds EHR orders that may need prior authorization. Requests can also be started manually.
- **Proof search.** Finds supporting documentation for each requirement, with the page and exact quote, including in scanned documents.
- **Gap detection.** Shows what is missing and drafts a question for the ordering doctor.
- **Submission package.** Builds one PDF with only the pages that support the request.
- **Targeted resubmission.** When a request is not approved, reopens only the items the payer named.
- **Policy monitoring.** Checks payer policies daily and guides the team through reviewing and approving changes.

EHR access is read-only. The AI model runs in the clinic's own environment, and every finding needs a person's confirmation.

## Quick start

The demo needs only [Docker](https://docs.docker.com/get-started/get-docker/).

```
docker compose -f compose.demo.yaml up -d --build --wait
```

Open http://localhost:8080 and choose a user.

| User | Role | What to try |
|---|---|---|
| Priya Demo | Authorization Specialist | Review proof, ask the doctor, build a package, record a decision |
| Marcus Demo | Authorization Manager | Assign requests, approve a checklist change, review the activity log |
| Alex Demo | System Administrator | Add a user, change a role |

The demo includes a fictional clinic and 12 synthetic patients. EHR and AI responses are simulated, so no outside connection is needed. Emails are captured in a local inbox at http://localhost:8025.

To stop the demo, run `docker compose -f compose.demo.yaml down`. Add `--volumes` to delete its data.

## Connect your own EHR and AI model

Live mode starts empty, with its own database, files, and accounts. Stop the demo first, because both use the same ports.

```
docker compose up -d --build --wait
docker compose run --rm setup --clinic "Your Clinic" --name "Your Name" --email you@clinic.example
```

The first administrator receives a password link in the local inbox at http://localhost:8025. To get the inbox login, run `docker compose exec mail cat /keys/mail/login`.

The administrator then adds the team. A specialist starts a checklist from the library, and a manager approves it. To find orders automatically, a manager also adds the order codes the clinic uses.

Both connections are optional. Without an EHR, files are uploaded manually. Without an AI model, the team marks the proof on each page.

<details>
<summary><b>Connect an EHR</b></summary>

The administrator opens **Clinic settings**, selects **Set up**, and enters the EHR's address. For a hospital's own EHR, the app creates a key. Give its public half to the EHR's team, and enter the client ID and sign-in address they send back.

New settings are tested first and used only if the test works. Each change needs the administrator's password and is recorded in the activity log.

<img src="docs/media/ehr-connection.webp" width="560" alt="The EHR connection in Clinic settings, connected to Oracle Health's public sandbox, with the last test and buttons to edit and test it.">

The connection can also be set on the server. Add these settings to a `.env` file next to `compose.yaml`, then run `docker compose up -d`. A connection set up on the screen is used first.

| Setting | Description |
|---|---|
| `EHR_HOSTS` | The only hosts the app may connect to from the screen, with commas. If empty, any public address is allowed and private ones are refused. |
| `EHR_URL` | The FHIR R4 address |
| `EHR_KIND` | `oracle` for Oracle Health, `standard` for others that follow US Core |
| `EHR_TOKEN_URL`, `EHR_CLIENT_ID`, `EHR_KEY_ID` | Sign-in details from the EHR's developer portal |
| `EHR_KEYS` | The folder that holds `private_key.pem` for that sign-in |
| `EHR_PATIENTS` or `EHR_GROUP` | Which patients to check, for EHRs that list orders one patient at a time |

Tested with Oracle Health's public sandbox, which needs no sign-in. The sign-in flow for a hospital's own EHR has been tested only against a simulated server.

</details>

<details>
<summary><b>Connect a local AI model</b></summary>

Any server with an OpenAI-compatible chat API works. Development used llama.cpp with Gemma 4 12B:

```
llama-server -m gemma-4-12b.gguf --port 8899 -c 8192 -ngl 99 --jinja
AI_URL=http://host.docker.internal:8899/v1 docker compose up -d --wait
```

This model needs about 7 GB of memory and takes about 2 to 4 minutes per patient on a laptop. Public addresses are refused, so patient records stay in the clinic's environment.

</details>

## Project status

The full workflow is built and tested with synthetic patient data. EHR reading has been tested with Oracle Health's public sandbox, and proof search with a local AI model. One very large test record could not be read in full within the time limit, so its items were marked "Could not check".

It has not been used in a clinic or with real patient records. See [production readiness](docs/SECURITY_AND_COMPLIANCE.md#production-readiness) for what a live deployment would add.

## Documentation

| Document | Contents |
|---|---|
| [How it works](docs/HOW_IT_WORKS.md) | The clinical and administrative workflow, from order to decision |
| [Architecture](docs/ARCHITECTURE.md) | System components, patient data flow, and design principles |
| [Technical design](docs/TECHNICAL_DESIGN.md) | Proof verification, request lifecycle, and background jobs |
| [Database design](docs/DATABASE_DESIGN.md) | Data model, access rules, and integrity checks |
| [Security and compliance](docs/SECURITY_AND_COMPLIANCE.md) | HIPAA safeguards, role-based access, audit trail, and production readiness |

## Tech stack

| Layer | Technology |
|---|---|
| Front end | React, TypeScript, Vite |
| Back end | Python, FastAPI |
| Database | PostgreSQL |
| Document reading | RapidOCR, pypdfium2 |
| AI model | Any local model, developed with Gemma 4 12B on llama.cpp |
| Health data standard | FHIR R4 |
| Deployment | Docker Compose, Caddy |

## Development

Requires Docker, [uv](https://docs.astral.sh/uv/) and Node 26 or newer.

```
cd ui && npm ci && npx playwright install chromium-headless-shell && cd ..
make check   # format, lint and types
make test    # server and browser tests
```

## License

[Apache 2.0](LICENSE)

This is an independent personal project. It is not affiliated with or endorsed by CMS or any payer, and it does not provide medical, billing, or legal advice.
