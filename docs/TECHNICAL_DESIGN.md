# Technical design

How proof is verified, how a request moves from order to decision, and how background work runs. Written for engineers.

## Finding and verifying proof

![The AI model gets the topic of a checklist item and copies facts with quotes. Code checks each quote, drops the ones that fail, and compares the rest with the target. A person decides on the result.](media/finding-proof.svg)

The AI model extracts facts. Code evaluates them, and a person makes the decision.

1. **The AI gets the topic, not the target.** It is asked how many headache days a month the record shows. It is not told that the policy requires 15, so it cannot lean toward the expected answer.
2. **Every fact needs a source.** Each one comes with a page number and an exact quote.
3. **Code verifies the quote.** If the words are not on that page, or the number is not in the quote, the fact is dropped.
4. **Code compares the fact with the target.** The same facts always give the same result.
5. **A person makes the decision.** The database refuses to settle an item without one.

Structured EHR data, such as an assessment score, is read directly by code. Hidden text in a PDF is never used as proof. If a note contains instructions aimed at the AI, the most it can cause is a wrong suggestion, which code and a person still review.

### Item results

| Result | Meaning |
|---|---|
| **Found** | The proof meets the rule |
| **Unclear** | Pages conflict, or a word such as "no" or "denies" may reverse the meaning |
| **Missing** | The record does not address the item |
| **Not met** | The record addresses the item, but does not meet the rule |
| **Could not check** | Part of the record could not be read, so the result is not known |
| **Not needed** | A person marked the item as not applicable and gave a reason |

An item is settled only with accepted proof from a **signed** page or a coded record, or with a written reason why it is not needed.

### Rule types

Rules are stored as data. The code supports five types, and the targets come from the checklist.

| Type | Example |
|---|---|
| Number | 15 or more headache days a month |
| Drop | Headache days reduced by a set percentage after treatment |
| Choice | One of a few answers, such as yes or no |
| Statement | A finding the record must document |
| Medicines | Medicines from several classes that did not work, or that the patient could not take |

A rule without an automated check still gets suggested pages for a person to review.

## Request lifecycle

![A request goes from new to searching, needs review, waiting for doctor, ready and sent. It ends as approved or not approved, and is then closed.](media/request-statuses.svg)

During review, the status is calculated from the checklist items:

- **Ready** when every item is settled
- **Waiting for doctor** when every open item has been asked
- **Needs review** in all other cases

The database verifies each status change against the saved records. For example, it refuses "Sent" without a recorded submission, and a decision without either. Undoing a step on a ready request returns it to review.

A closed request cannot be reopened. A resubmission creates a new request linked to the original, with only the items named by the payer open.

### Simultaneous edits

Each request has a version number that increases with every change. If someone else saved first, the second user is asked to refresh, so no work is overwritten.

## Background work

Retrieving a record and searching it can take minutes. These jobs are queued in the database, so they continue after a sign-out or a restart.

| Guarantee | How it works |
|---|---|
| No duplicate jobs | Each job has a unique key that names the work |
| No lost work | Each job is claimed with a time limit. If a worker stops, another one takes over. |
| No late overwrites | A worker that lost its claim cannot save a result |
| Automatic retries | Up to 3 attempts, with a longer wait each time. After that, the team is notified and can continue manually. |
| Correct order | The proof search starts only after all of the patient's new files are read |
| Fair scheduling | The clinic that used the least processing time in the last hour goes first. |
| No waiting for a test | A test of the EHR connection runs next to the other work, not in line behind it |

Jobs hold ids only, never patient details. Progress is visible on every page.

## Submission package

The PDF contains a cover page, an index of the proof for each rule, and only the pages used as proof. If an answer changes, the package must be rebuilt, and only the latest version can be submitted. After submission, the package and its proof are locked.

## Ready-made checklists

The `library/` folder holds one JSON file per checklist. The app reads the folder while it runs, so a new file needs no release. Using one creates a draft, which goes through the clinic's normal approval.

To publish an update, edit the file and raise its `edition`. Clinics that use it can then start a draft from the update. Their own rules are kept, and rules removed from the library are retired, not deleted.

## Testing

`make test` runs both test suites.

- **Server tests** run against a real PostgreSQL. Many bypass the API and query the database directly, to prove that each role is limited there too.
- **Browser tests** run against a fresh demo. They cover the main workflows for each role and check accessibility.
