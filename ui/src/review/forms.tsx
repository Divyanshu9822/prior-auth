import { useState, type FormEvent, type ReactNode } from "react";

import { Area, Field } from "../shared/Field";
import { Notice } from "../shared/Notice";
import { useToast } from "../shared/Toast";
import type { Item, OpenRequest } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import type { Place } from "./Checklist";
import { isDone, questionFor } from "./itemWords";
import type { Send } from "./useReview";
import { useUndo } from "./useUndo";

interface FormProps {
  item: Item;
  data: OpenRequest;
  path: string;
  send: Send;
  onFinished: (answer: OpenRequest, stay: boolean) => void;
  onReturn: (answer: OpenRequest, item: string) => void;
  onCancel: () => void;
}

const read = (event: FormEvent, name: string) =>
  String(new FormData(event.currentTarget as HTMLFormElement).get(name) ?? "").trim();

/** Some browsers never answer when copying is blocked, so this gives up after a second. */
function copy(text: string): Promise<boolean> {
  const late = new Promise<boolean>((done) => setTimeout(() => done(false), 1000));
  try {
    return Promise.race([
      navigator.clipboard.writeText(text).then(
        () => true,
        () => false,
      ),
      late,
    ]);
  } catch {
    return Promise.resolve(false);
  }
}

export function Box({
  title,
  button,
  children,
  onCancel,
  onSave,
}: {
  title: string;
  button: string;
  children: ReactNode;
  onCancel: () => void;
  onSave: (event: FormEvent) => Promise<void>;
}) {
  const { busy, problem, submit } = useSubmit(onSave);
  return (
    <form className="stack box" aria-label={title} onSubmit={(event) => void submit(event)}>
      <h3>{title}</h3>
      {problem && <Notice tone="bad">{problem}</Notice>}
      {children}
      <div className="actions">
        <button className="btn main" disabled={busy}>
          {button}
        </button>
        <button className="btn" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export function AskForm({ item, data, send, onFinished, onCancel }: FormProps) {
  const { say } = useToast();
  const others = data.items.filter(
    (one) => one.id !== item.id && !isDone(one) && !one.question && one.status !== "found",
  );
  const [together, setTogether] = useState(false);
  const asked = together ? [item, ...others] : [item];

  async function save(event: FormEvent) {
    const wording = read(event, "wording");
    const copied = await copy(wording);
    const answer = await send("/questions", { wording, items: asked.map((one) => one.id) });
    say(
      copied
        ? "Question copied. Send it to the doctor in the EHR."
        : "Question saved. Copy it from the notice, then send it in the EHR.",
    );
    onFinished(answer, !copied);
  }

  return (
    <Box title="Question for the doctor" button="Copy question" onCancel={onCancel} onSave={save}>
      <Area
        key={String(together)}
        name="wording"
        label="Question"
        rows={7}
        maxLength={4000}
        defaultValue={questionFor(asked)}
      />
      {others.length > 0 && (
        <label className="tick">
          <input
            type="checkbox"
            name="together"
            checked={together}
            onChange={(event) => setTogether(event.target.checked)}
          />
          Ask about{" "}
          {others.length === 1 ? "the other open item" : `the other ${others.length} open items`}{" "}
          too
        </label>
      )}
      <p className="soft small">
        Send it with the EHR's own messages. The doctor adds the answer to the record and signs it.
        A chat reply is not proof.
      </p>
    </Box>
  );
}

const WRONG = {
  not_supported: "The words do not support it",
  newer_note: "There is a newer note",
  other_topic: "It is about something else",
  other_patient: "It is about another patient",
};

export function WrongForm({ path, send, onFinished, onCancel }: FormProps) {
  async function save(event: FormEvent) {
    onFinished(await send(`${path}/reject`, { why: read(event, "why") }), true);
  }
  return (
    <Box
      title="Why is this finding wrong?"
      button="Reject finding"
      onCancel={onCancel}
      onSave={save}
    >
      <div className="field">
        <label htmlFor="why">Reason</label>
        <select id="why" name="why">
          {Object.entries(WRONG).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </div>
    </Box>
  );
}

export function NotNeededForm({ item, path, send, onFinished, onReturn, onCancel }: FormProps) {
  const { say } = useToast();
  const undo = useUndo(send, onReturn);
  async function save(event: FormEvent) {
    const answer = await send(`${path}/not-needed`, { reason: read(event, "reason") });
    say(`Marked as not needed: ${item.title}`, undo(item, answer));
    onFinished(answer, false);
  }
  return (
    <Box
      title="Not needed for this patient"
      button="Mark as not needed"
      onCancel={onCancel}
      onSave={save}
    >
      <Field
        name="reason"
        label="Why does this rule not apply?"
        maxLength={300}
        help="Your name is saved with this reason."
      />
    </Box>
  );
}

export function ProofForm({
  item,
  path,
  data,
  place,
  send,
  onFinished,
  onReturn,
  onCancel,
}: FormProps & { place: Place }) {
  const { say } = useToast();
  const undo = useUndo(send, onReturn);
  const doc = data.documents.find((one) => one.id === place.document_id);

  async function save(event: FormEvent) {
    const answer = await send(`${path}/proof`, {
      document_id: place.document_id,
      page: place.page,
      quote: read(event, "quote"),
      value: read(event, "value"),
    });
    const signed = doc?.signed === "yes";
    if (signed) say("Proof added and confirmed.", undo(item, answer));
    else say("Proof added. The page must be signed before you can confirm it.");
    onFinished(answer, !signed);
  }
  return (
    <Box title={`Proof from: ${doc?.title}`} button="Add proof" onCancel={onCancel} onSave={save}>
      <Area
        name="quote"
        label="Words on the page"
        rows={3}
        maxLength={2000}
        defaultValue={place.quote}
        help="Select the words on the open page, or type them exactly"
      />
      <Field name="value" label="What it says, in short" maxLength={300} />
    </Box>
  );
}
