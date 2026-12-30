# How it works

The prior authorization workflow, from the doctor's order to the payer's decision. Written for clinical, administrative, and product readers.

## Key terms

| Term | Meaning |
|---|---|
| **Prior authorization** | A payer's approval before a treatment is given, often required for payment |
| **Provider** | The clinic or hospital that gives the treatment |
| **Payer** | Medicare, Medicaid, or a commercial insurer |
| **Coverage policy** | The payer's document that says when it covers a treatment |
| **Coverage criteria** | The requirements in that policy. In the app, they form a **checklist**. |
| **Proof** | Supporting documentation: the exact words in the record that show a requirement is met |
| **Package** | One PDF with the supporting pages, ready to submit |
| **Authorization team** | The specialists and managers who prepare and submit requests |
| **EHR** | Electronic health record, where doctors keep notes and orders |

The examples below use the first ready-made checklist, Botox for chronic migraine under Medicare. One of its requirements is 15 or more headache days a month.

## From order to decision

![The journey of a request across four lanes: doctor, app, authorization team and payer. Missing proof goes back to the doctor, and a request that is not approved goes back to the team.](media/full-journey.svg)

1. **Order.** The doctor orders the treatment in the EHR, as usual. Doctors do not need to use this app.
2. **Intake.** The app finds the order and matches it to a checklist. A specialist confirms the match.
3. **Proof search.** The app reads the record and suggests proof for each item, with the page and exact quote.
4. **Review.** A specialist confirms, corrects, or rejects each finding.
5. **Doctor question.** If something is missing, the app drafts a question and the specialist copies it into the EHR. When the doctor adds a signed note, the app finds it and checks it.
6. **Package.** Once every item is settled, the app builds the PDF.
7. **Submission.** The specialist submits it by portal, fax, or mail, and records it in the app.
8. **Decision.** The specialist records the payer's decision: approved, partly approved, or not approved. The app calculates the last day an approval is valid.

**Review (step 4).** The finding is next to the note it came from, with the exact words highlighted.

![A finding with its quote, next to the signed note with the same words highlighted.](media/review.webp)

**Doctor question (step 5).** When something is missing, the app shows where it looked and drafts the question.

![An item that was not found in the record, with a drafted question for the doctor.](media/doctor-question.webp)

### What the app does, and what people decide

| Step | The app | The authorization team |
|---|---|---|
| Proof search | Suggests proof | Confirms it, or adds its own |
| Missing documentation | Drafts the question | Sends it to the doctor through the EHR |
| Package | Builds the PDF | Submits it to the payer |
| Policy change | Shows what changed and can suggest wording | Decides what the checklist says |

The app has read-only access to the EHR and does not submit requests itself.

### When a request is not approved

The specialist records the decision and selects the items named in the payer's letter. The app then closes the original request and creates a linked **resubmission**. Only the named items reopen, and all other confirmed proof carries over.

The original submission stays unchanged, so the provider always has a record of what the payer received.

### How work is prioritized

The work list puts the most urgent request first. Its "Send by" date is the treatment date minus the payer's response time, which is 7 days for Medicare.

- Treatments planned after their approval expires move to the top.
- Unanswered doctor questions come back as reminders after 2 working days. Each clinic can change this.
- A specialist can close a request at any point, with a reason.

![The work list, with the most urgent request first and the next step for each patient.](media/work-list.webp)

## When a payer changes its policy

![Code reads the policy page once a day and lists what changed. Local AI can suggest wording. A reviewer decides on each suggestion, and a manager who wrote none of it approves the new version.](media/policy-change.svg)

An outdated checklist can lead to a denial, so the app checks each policy page once a day.

1. **Detect.** Code compares the page with the last saved copy. AI is not involved in this step.
2. **Suggest.** The local AI model can propose wording for the changed sentences.
3. **Review.** A specialist or manager accepts, edits, or rejects each suggestion.
4. **Approve.** A manager approves the new version and sets its start date. Managers cannot approve their own wording.

Some Medicare pages require a license agreement. The app does not accept it, and asks the team to check that page manually.

Earlier versions are kept, and each request stays on the version it started with. Every past decision can be traced to the policy that applied.

![The policy text before and after the change, with suggested wording for the checklist.](media/policy-change.webp)

## Adding a treatment

Treatments, payers, requirements, and time limits are set up on screen, with no software release. Any US clinic can add its own.

1. Enter the treatment, the payer, and the coverage policy.
2. Add each requirement in plain words.
3. Send the checklist for approval by a manager who did not write any of it.
4. List the order codes the clinic uses for this treatment, so the app can find its orders in the EHR. Without codes, the team starts each request by hand.

Medicare coverage policies can differ by region. Before using a ready-made checklist, confirm that it covers your state.
