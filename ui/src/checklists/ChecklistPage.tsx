import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";

import { api, messageOf } from "../shared/api";
import { showDay } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import { useToast } from "../shared/Toast";
import type { Checklist, ChecklistVersion } from "../shared/types";
import { FormDialog } from "../shared/FormDialog";
import { OrderCodes } from "./OrderCodes";
import { PolicyChangePanel } from "./PolicyChangePanel";
import { PolicyFields, policyIn } from "./PolicyFields";
import { RuleTable } from "./RuleTable";
import { usePolicyChange } from "./usePolicyChange";
import { VersionActions } from "./VersionActions";

const STATES = { draft: "draft", in_review: "waiting for approval", approved: "approved" };

export function ChecklistPage() {
  const { id = "" } = useParams();
  const person = usePerson();
  const cache = useQueryClient();
  const { say } = useToast();
  const [chosen, setChosen] = useState<number | null>(null);
  const [starting, setStarting] = useState(false);
  const { data, error } = useQuery({
    queryKey: ["checklists", id],
    queryFn: () => api<Checklist>("GET", `/checklists/${id}`),
  });

  const policy = usePolicyChange(id);

  async function changed(message: string) {
    await cache.invalidateQueries({ queryKey: ["checklists"] });
    say(message);
  }

  /** After a change to the draft, the draft is what the person wants to see. */
  async function draftChanged(message: string) {
    setChosen(null);
    await changed(message);
  }

  async function startDraft(values: Record<string, string>) {
    const policy = values.source_url ? policyIn(values) : null;
    await api("POST", `/checklists/${id}/drafts`, { policy });
    setChosen(null);
    await changed("Draft started from the newest version.");
  }

  if (error) return <Notice tone="bad">{messageOf(error)}</Notice>;
  const newest = data?.versions[0];
  if (!data || !newest) return null;
  const version = data.versions.find((v) => v.number === chosen) ?? newest;
  const canWrite = hasRole(person, "specialist", "manager");

  return (
    <div className="page-body stack">
      <Link className="back" to="/checklists">
        <ArrowLeft className="icon" aria-hidden />
        Checklists
      </Link>
      <div className="page-head">
        <div>
          <h1>{data.name}</h1>
          <p className="soft">
            {data.payer}, {data.region}. Policy {data.policy_code}, {data.policy_title}.
          </p>
        </div>
        <div className="actions">
          <div className="field">
            <label htmlFor="version">Version</label>
            <select
              id="version"
              value={version.number}
              onChange={(event) => setChosen(Number(event.target.value))}
            >
              {data.versions.map((v) => (
                <option key={v.id} value={v.number}>
                  {v.number}, {STATES[v.state]}
                </option>
              ))}
            </select>
          </div>
          {canWrite && newest.state === "approved" && (
            <button className="btn main" onClick={() => setStarting(true)}>
              Start a new version
            </button>
          )}
        </div>
      </div>
      {policy.error && <Notice tone="bad">{messageOf(policy.error)}</Notice>}
      {policy.data && (
        <PolicyChangePanel
          checklist={id}
          change={policy.data}
          rules={newest.rules}
          onChanged={draftChanged}
        />
      )}
      <Facts version={version} />
      <VersionActions key={version.id} version={version} onChanged={changed} />
      <RuleTable
        version={version}
        canWrite={canWrite && version.state === "draft"}
        onChanged={changed}
      />
      <OrderCodes
        checklist={id}
        codes={data.order_codes}
        canChange={hasRole(person, "manager")}
        onChanged={changed}
      />
      {starting && <StartDraft onSave={startDraft} onClose={() => setStarting(false)} />}
    </div>
  );
}

function StartDraft({
  onSave,
  onClose,
}: {
  onSave: (values: Record<string, string>) => Promise<void>;
  onClose: () => void;
}) {
  const [newPolicy, setNewPolicy] = useState(false);
  return (
    <FormDialog title="Start a new version" button="Start draft" onSave={onSave} onClose={onClose}>
      <p className="soft">
        It starts as a copy. The version in use stays in use until someone approves the new one.
      </p>
      <label className="tick">
        <input
          type="checkbox"
          name="new_policy"
          checked={newPolicy}
          onChange={(event) => setNewPolicy(event.target.checked)}
        />
        The payer published a new policy
      </label>
      {newPolicy && <PolicyFields />}
    </FormDialog>
  );
}

function Facts({ version }: { version: ChecklistVersion }) {
  return (
    <p className="soft">
      The payer has {version.answer_days} days to decide, and an approval lasts{" "}
      {version.approval_days} days. Started by {version.written_by}
      {version.approved_by &&
        version.effective_from &&
        `, approved by ${version.approved_by}, in use from ${showDay(version.effective_from)}`}
      .
    </p>
  );
}
