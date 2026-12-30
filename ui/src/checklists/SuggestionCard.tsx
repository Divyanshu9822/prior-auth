import { useState, type FormEvent } from "react";

import { api } from "../shared/api";
import { Notice } from "../shared/Notice";
import type { PolicySuggestion } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { NewRuleFields, newRuleIn } from "./NewRuleFields";

interface Props {
  suggestion: PolicySuggestion;
  canWrite: boolean;
  onChanged: (message: string) => Promise<void>;
}

const ACTIONS = { add: "New rule", edit: "Change a rule", retire: "Retire a rule" };
const DECIDED = {
  open: "",
  accepted: "Accepted",
  changed: "Accepted with other wording",
  rejected: "Rejected",
};

export function SuggestionCard({ suggestion: one, canWrite, onChanged }: Props) {
  return (
    <section className="stack rule" aria-label={one.title ?? "New rule"}>
      <h3>
        {ACTIONS[one.action]}
        {one.title && `: ${one.title}`}
      </h3>
      <div className="cols">
        <div>
          <h4>Checklist now</h4>
          <p>{one.current_wording ?? "Not on the checklist"}</p>
        </div>
        <div>
          <h4>
            {one.made_by === "ai" ? "Suggested by the AI" : "Written by the authorization team"}
          </h4>
          <p>{one.suggested_wording ?? "Stop checking this. The policy no longer asks for it."}</p>
          {one.state === "changed" && (
            <>
              <h4>Changed by {one.decided_by}</h4>
              <p>{one.final_wording}</p>
            </>
          )}
        </div>
      </div>
      <p className="soft small">Policy: “{one.policy_quote}”</p>
      {one.state === "open" ? (
        canWrite ? (
          <Decide suggestion={one} onChanged={onChanged} />
        ) : (
          <p className="soft">Waiting for someone to check the wording.</p>
        )
      ) : (
        <p className="soft">
          {DECIDED[one.state]} by {one.decided_by}
        </p>
      )}
    </section>
  );
}

function Decide({ suggestion: one, onChanged }: Omit<Props, "canWrite">) {
  const [wording, setWording] = useState(one.suggested_wording ?? "");
  const path = `/suggestions/${one.id}/decide`;
  const accept = useSubmit(async (event: FormEvent) => {
    const values = new FormData(event.currentTarget as HTMLFormElement);
    await api("POST", path, {
      accept: true,
      wording: wording || null,
      rule: one.action === "add" ? newRuleIn(values, `${one.id}-`) : null,
    });
    await onChanged("Saved in the draft. Send it for approval when the wording is ready.");
  });
  const reject = useSubmit(async () => {
    await api("POST", path, { accept: false });
    await onChanged("Suggestion rejected. It is kept in the history.");
  });
  const problem = accept.problem ?? reject.problem;
  const busy = accept.busy || reject.busy;
  const field = `wording-${one.id}`;

  return (
    <form className="stack" onSubmit={(event) => void accept.submit(event)}>
      {problem && <Notice tone="bad">{problem}</Notice>}
      {one.action === "add" && <NewRuleFields prefix={`${one.id}-`} />}
      {one.action !== "retire" && (
        <div className="field">
          <label htmlFor={field}>New wording</label>
          <textarea
            id={field}
            rows={3}
            required
            maxLength={2000}
            value={wording}
            onChange={(event) => setWording(event.target.value)}
          />
          <p className="soft small">Edit it as needed. Nothing changes until a manager approves.</p>
        </div>
      )}
      <div className="actions">
        <button className="btn main" disabled={busy}>
          Add to draft
        </button>
        <button
          className="btn"
          type="button"
          disabled={busy}
          onClick={(event) => void reject.submit(event)}
        >
          Reject suggestion
        </button>
      </div>
    </form>
  );
}
