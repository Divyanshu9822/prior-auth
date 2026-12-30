import { CircleCheck, CircleDashed } from "lucide-react";
import { useState } from "react";

import { api } from "../shared/api";
import { showDay } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import type { PolicyChange, Rule, TextPiece } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { OwnWording } from "./OwnWording";
import { SuggestionCard } from "./SuggestionCard";

interface Props {
  checklist: string;
  change: PolicyChange;
  /** The rules of the newest version, for writing your own wording. */
  rules: Rule[];
  onChanged: (message: string) => Promise<void>;
}

const STEPS = ["Policy change found", "Wording checked", "A second person approves"];
const REACHED = { open: 1, in_review: 2, approved: 3, rejected: 3 };

export function PolicyChangePanel({ checklist, change, rules, onChanged }: Props) {
  const person = usePerson();
  const [writing, setWriting] = useState(false);
  const open = change.state === "open" || change.state === "rejected";
  const canWrite = open && hasRole(person, "specialist", "manager");

  return (
    <section className="panel stack" aria-label="Policy change">
      <div>
        <h2>The policy changed</h2>
        <p className="soft">
          Policy version {change.label} replaces version {change.before_label}. In effect from{" "}
          {showDay(change.effective_from)}.{" "}
          <a href={change.source_url} target="_blank" rel="noreferrer">
            Open the policy page
          </a>
        </p>
      </div>
      {change.state !== "rejected" && <Steps reached={REACHED[change.state]} />}
      <Outcome change={change} />
      {change.changes.length === 0 && (
        <p>Only the payer's note changed. The rules read the same as before.</p>
      )}
      {change.changes.map((one, n) => (
        <div className="cols" key={n}>
          <PolicyText title="Policy before" pieces={one.before} tag="del" />
          <PolicyText title="Policy now" pieces={one.after} tag="ins" />
        </div>
      ))}
      {change.payer_note.length > 0 && (
        <div>
          <h3>The payer's own note</h3>
          <p className="soft">
            {change.payer_note.join(" ")} This note can leave things out, so go by the full text.
          </p>
        </div>
      )}
      {change.suggestions.map((one) => (
        <SuggestionCard key={one.id} suggestion={one} canWrite={canWrite} onChanged={onChanged} />
      ))}
      {canWrite && (
        <div className="actions">
          <button className="btn" onClick={() => setWriting(true)}>
            Write your own wording
          </button>
          <StillRight checklist={checklist} change={change} onChanged={onChanged} />
        </div>
      )}
      {writing && (
        <OwnWording
          checklist={checklist}
          change={change}
          rules={rules}
          onChanged={onChanged}
          onClose={() => setWriting(false)}
        />
      )}
    </section>
  );
}

function Steps({ reached }: { reached: number }) {
  return (
    <ol className="steps">
      {STEPS.map((step, n) => {
        const Icon = n < reached ? CircleCheck : CircleDashed;
        const state = n < reached ? "done" : n === reached ? "now" : "";
        return (
          <li key={step} className={state} aria-current={state === "now" ? "step" : undefined}>
            <Icon className="icon" aria-hidden />
            {step}
          </li>
        );
      })}
    </ol>
  );
}

function Outcome({ change }: { change: PolicyChange }) {
  if (change.state === "approved")
    return <Notice tone="good">The approved checklist was checked against this policy.</Notice>;
  if (change.state === "in_review")
    return (
      <Notice tone="info">
        The new version is waiting for a manager who did not write any of it.
      </Notice>
    );
  if (change.state === "rejected")
    return (
      <Notice tone="info">
        Suggestion rejected. The approved checklist stays in use, and the suggestion is kept.
      </Notice>
    );
  return null;
}

function PolicyText({
  title,
  pieces,
  tag: Tag,
}: {
  title: string;
  pieces: TextPiece[];
  tag: "ins" | "del";
}) {
  return (
    <div>
      <h3>{title}</h3>
      <p className="policy" tabIndex={0} role="group" aria-label={title}>
        {pieces.length === 0 && <span className="soft">Nothing about this</span>}
        {pieces.map(([text, changed], n) => (
          <span key={n}>{changed ? <Tag>{text}</Tag> : text} </span>
        ))}
      </p>
    </div>
  );
}

function StillRight({ checklist, change, onChanged }: Omit<Props, "rules">) {
  const { busy, problem, submit } = useSubmit(async () => {
    await api("POST", `/checklists/${checklist}/still-right`, {
      policy_version_id: change.policy_version_id,
    });
    await onChanged("Saved in the draft. Send it for approval so a second person can agree.");
  });
  return (
    <form onSubmit={(event) => void submit(event)}>
      {problem && <Notice tone="bad">{problem}</Notice>}
      <button className="btn" disabled={busy}>
        Confirm the other rules
      </button>
    </form>
  );
}
