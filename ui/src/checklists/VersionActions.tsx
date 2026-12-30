import { useState } from "react";

import { api } from "../shared/api";
import { Field } from "../shared/Field";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import type { ChecklistVersion } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { FormDialog } from "../shared/FormDialog";
import { LimitFields, limitsIn } from "./LimitFields";

interface Props {
  version: ChecklistVersion;
  onChanged: (message: string) => Promise<void>;
}

export function VersionActions({ version, onChanged }: Props) {
  const person = usePerson();
  if (version.state === "draft" && hasRole(person, "specialist", "manager"))
    return <DraftActions version={version} onChanged={onChanged} />;
  if (version.state !== "in_review") return null;
  if (!hasRole(person, "manager"))
    return <Notice tone="info">Waiting for a manager to approve it.</Notice>;
  if (version.i_wrote_some)
    return (
      <Notice tone="info">
        You wrote part of this version, so another manager must approve it.
      </Notice>
    );
  return <ReviewActions version={version} onChanged={onChanged} />;
}

function DraftActions({ version, onChanged }: Props) {
  const [editing, setEditing] = useState(false);
  const path = `/checklist-versions/${version.id}`;
  const { busy, problem, submit } = useSubmit(async () => {
    await api("POST", `${path}/send`);
    await onChanged("Sent for approval. A manager who did not write any of it can approve it.");
  });
  const empty = version.rules.every((rule) => rule.retired);

  return (
    <>
      <form className="stack" onSubmit={(event) => void submit(event)}>
        {problem && <Notice tone="bad">{problem}</Notice>}
        <div className="actions">
          <button className="btn main" disabled={busy || empty}>
            Send for approval
          </button>
          <button className="btn" type="button" onClick={() => setEditing(true)}>
            Change time limits
          </button>
          {empty && <span className="soft">Add at least one rule first.</span>}
        </div>
      </form>
      {editing && (
        <FormDialog
          title="Time limits"
          button="Save time limits"
          onClose={() => setEditing(false)}
          onSave={async (values) => {
            await api("PATCH", path, limitsIn(values));
            await onChanged("Time limits saved.");
          }}
        >
          <LimitFields answer={version.answer_days} approval={version.approval_days} />
        </FormDialog>
      )}
    </>
  );
}

function ReviewActions({ version, onChanged }: Props) {
  const { today } = usePerson();
  const [approving, setApproving] = useState(false);
  const path = `/checklist-versions/${version.id}`;
  const { busy, problem, submit } = useSubmit(async () => {
    await api("POST", `${path}/return`);
    await onChanged("Sent back as a draft.");
  });

  return (
    <>
      <form className="stack" onSubmit={(event) => void submit(event)}>
        {problem && <Notice tone="bad">{problem}</Notice>}
        <div className="actions">
          <button className="btn main" type="button" onClick={() => setApproving(true)}>
            Approve version {version.number}
          </button>
          <button className="btn" disabled={busy}>
            Send back
          </button>
        </div>
      </form>
      {approving && (
        <FormDialog
          title={`Approve version ${version.number}?`}
          button="Approve"
          onClose={() => setApproving(false)}
          onSave={async ({ effective_from }) => {
            await api("POST", `${path}/approve`, { effective_from });
            await onChanged(`Version ${version.number} is approved.`);
          }}
        >
          <p>It can never be edited after this. Later changes need a new version.</p>
          <Field name="effective_from" label="In use from" type="date" defaultValue={today} />
        </FormDialog>
      )}
    </>
  );
}
