import { Check, CircleCheck, FileText, LoaderCircle, TriangleAlert } from "lucide-react";

import { useStep } from "../background/useBackground";
import { showDay } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { Status } from "../shared/Status";
import { useSession } from "../shared/session";
import { useToast } from "../shared/Toast";
import type { Item, OpenRequest, Proof } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { BeforeAfter } from "./BeforeAfter";
import type { Form, Place } from "./Checklist";
import { AskForm, NotNeededForm, ProofForm, WrongForm } from "./forms";
import { FileForm } from "./FileForm";
import { badgeOf, isDone, isWaiting, reasonFor, signedBy } from "./itemWords";
import { useUndo } from "./useUndo";
import type { Send } from "./useReview";

const NOT_READ = "Not read: ";

/** The EHR's own names for parts of a record, in plain words. */
const PARTS: Record<string, string> = {
  DocumentReference: "some notes",
  Condition: "diagnoses",
  MedicationRequest: "medicines",
  AllergyIntolerance: "allergies",
  Observation: "results and scores",
  Procedure: "procedures",
};
const partOf = (line: string) => {
  const name = line.slice(NOT_READ.length);
  return PARTS[name] ?? name;
};

interface Props {
  item: Item;
  data: OpenRequest;
  proof: Proof | undefined;
  form: Form;
  place: Place | null;
  send: Send;
  onForm: (form: Form) => void;
  onProof: (id: string) => void;
  onFinished: (answer: OpenRequest, stay: boolean) => void;
  /** After an undo, back to the item it was about. */
  onReturn: (answer: OpenRequest, item: string) => void;
  onAdded: (document: string) => void;
}

export function Finding(props: Props) {
  const { item, data, proof, form, place, send, onForm, onProof, onFinished, onReturn } = props;
  const step = useStep(data.request.id);
  const [text, tone, icon] = badgeOf(item);
  const path = `/items/${item.id}`;
  const answer = isDone(item)
    ? (item.settle_note ?? proof?.value ?? "Does not apply to this patient")
    : item.status === "found"
      ? proof?.value
      : reasonFor(item, data.documents);
  const shared = { item, data, path, send, onFinished, onReturn, onCancel: () => onForm(null) };

  return (
    <section className="finding" aria-label="Finding">
      <div className="scroll stack">
        <div>
          <h2>{item.title}</h2>
          <p>
            <span className="soft">The payer asks for:</span> {item.wording}
          </p>
          <p className="soft small">
            In our own words, from{" "}
            <a href={item.source_url} target="_blank" rel="noreferrer">
              policy version {item.policy_label}
            </a>
          </p>
        </div>
        <div className="answer stack">
          <Status text={text} tone={tone} icon={icon} />
          <p>
            <strong>{answer}</strong>
          </p>
        </div>
        {item.question && !isDone(item) && (
          <Notice tone="info">
            Asked on {item.asked_on && showDay(item.asked_on)}: {item.question}
          </Notice>
        )}
        {!isDone(item) && data.previous?.reasons && (
          <Notice tone="info">
            Look at this again. The decision on {showDay(data.previous.decided_on)} said:{" "}
            {data.previous.reasons}
          </Notice>
        )}
        {data.working && !isDone(item) && (
          <p className="soft with-icon" role="status">
            <LoaderCircle className="icon turning" aria-hidden />
            {step ?? "Checking the record"}. You can leave this page.
          </p>
        )}
        <BeforeAfter item={item} />
        {["missing", "could_not_check"].includes(item.status) && item.looked_in.length > 0 && (
          <div>
            <h3>Where the search looked</h3>
            <ul className="searched">
              {item.looked_in.map((where) => (
                <li key={where}>
                  {where.startsWith(NOT_READ) ? (
                    <TriangleAlert className="icon warn" aria-hidden />
                  ) : (
                    <Check className="icon" aria-hidden />
                  )}
                  {where.startsWith(NOT_READ) ? `Not read: ${partOf(where)}` : where}
                </li>
              ))}
            </ul>
          </div>
        )}
        {item.proofs.length > 0 && (
          <Sources data={data} proofs={item.proofs} current={proof?.id} onProof={onProof} />
        )}
        {form === "ask" && <AskForm {...shared} />}
        {form === "wrong" && <WrongForm {...shared} />}
        {form === "not_needed" && <NotNeededForm {...shared} />}
        {form === "file" && (
          <FileForm
            requestId={data.request.id}
            onAdded={props.onAdded}
            onCancel={() => onForm(null)}
          />
        )}
        {form === "proof" && place && <ProofForm key={place.quote} {...shared} place={place} />}
      </div>
      {form === null && <Actions {...props} path={path} />}
    </section>
  );
}

function Sources({
  data,
  proofs,
  current,
  onProof,
}: {
  data: OpenRequest;
  proofs: Proof[];
  current: string | undefined;
  onProof: (id: string) => void;
}) {
  return (
    <div>
      <h3>{proofs.length > 1 ? "What each page says" : "Where it says so"}</h3>
      <div className="sources">
        {proofs.map((proof) => {
          const doc = data.documents.find((one) => one.id === proof.document_id);
          return (
            <button
              key={proof.id}
              aria-pressed={proof.id === current}
              onClick={() => onProof(proof.id)}
            >
              <FileText className="icon" aria-hidden />
              <span>
                <strong>{proof.value}</strong>
                <br />
                {doc?.title}
                {doc?.written_on && `, ${showDay(doc.written_on)}`}
              </span>
              <q className="soft">“{proof.quote}”</q>
              <span className="soft small">{doc && signedBy(doc)}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function Actions({
  item,
  data,
  proof,
  send,
  path,
  onForm,
  onFinished,
  onReturn,
}: Props & { path: string }) {
  const { say } = useToast();
  const undo = useUndo(send, onReturn);
  const { session } = useSession();
  const signed = data.documents.find((doc) => doc.id === proof?.document_id)?.signed === "yes";
  const act =
    (action: string, body: object, message: string, stay = false) =>
    async () => {
      const answer = await send(`${path}/${action}`, body);
      say(
        answer.request.status === "ready" ? "Every item is confirmed." : message,
        action === "confirm" ? undo(item, answer) : undefined,
      );
      onFinished(answer, stay);
    };
  const confirm = useSubmit(
    act(
      "confirm",
      item.status === "unclear" ? { proof_id: proof?.id } : {},
      `Confirmed: ${item.title}`,
    ),
  );
  const reopen = useSubmit(act("reopen", {}, `Reopened: ${item.title}`, true));
  const end = (outcome: string, message: string) => act("end-question", { outcome }, message, true);
  const cannot = useSubmit(end("cannot_confirm", "Recorded. Look for another source."));
  // What could not be read for one item could not be read for the others either.
  const again =
    item.status === "could_not_check"
      ? data.items.filter((one) => one.status === item.status && !isDone(one))
      : [item];
  const look = useSubmit(async () => {
    onFinished(await send("/look-again", { items: again.map((one) => one.id) }), true);
  });
  const problem = look.problem ?? confirm.problem ?? reopen.problem ?? cannot.problem;

  if (!data.can_edit)
    return (
      <footer>
        <span className="soft">
          {data.request.status === "closed"
            ? "This request is closed."
            : data.request.sent_on
              ? "This request was sent, so the checklist is locked."
              : "Only a specialist can change the checklist."}
        </span>
      </footer>
    );
  const ask = (
    <button className="btn" onClick={() => onForm("ask")}>
      Ask the doctor
    </button>
  );
  const own = (
    <button className="btn" onClick={() => onForm("proof")}>
      Add proof from a page
    </button>
  );
  const skip = (
    <button className="btn plain" onClick={() => onForm("not_needed")}>
      Not needed
    </button>
  );
  const busy = data.working || look.busy || confirm.busy || reopen.busy || cannot.busy;

  return (
    <footer>
      {problem && <Notice tone="bad">{problem}</Notice>}
      {isDone(item) ? (
        item.settled_by ? (
          <>
            <Status text={`Confirmed by ${item.settled_by}`} tone="good" icon={CircleCheck} />
            <button className="btn" disabled={busy} onClick={(e) => void reopen.submit(e)}>
              Reopen
            </button>
          </>
        ) : (
          <span className="soft">No action needed for this item.</span>
        )
      ) : isWaiting(item) ? (
        <>
          {session.reads_ehr && (
            <button className="btn main" disabled={busy} onClick={(e) => void look.submit(e)}>
              Check for new notes
            </button>
          )}
          {own}
          <button className="btn" disabled={busy} onClick={(e) => void cannot.submit(e)}>
            Record that the doctor cannot confirm
          </button>
        </>
      ) : item.status === "found" ? (
        <>
          <button className="btn main" disabled={busy} onClick={(e) => void confirm.submit(e)}>
            <Check className="icon" aria-hidden />
            Confirm
          </button>
          <button className="btn" onClick={() => onForm("wrong")}>
            Reject finding
          </button>
          {ask}
          {skip}
        </>
      ) : (
        <>
          {item.status === "unclear" && proof && signed && (
            <button className="btn main" disabled={busy} onClick={(e) => void confirm.submit(e)}>
              Use “{proof.value}”
            </button>
          )}
          {item.status === "could_not_check" && (session.reads_ehr || session.searches) && (
            <button className="btn main" disabled={busy} onClick={(e) => void look.submit(e)}>
              Search again
            </button>
          )}
          {ask}
          {own}
          {skip}
        </>
      )}
    </footer>
  );
}
