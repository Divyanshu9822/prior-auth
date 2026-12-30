import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, CircleDashed, Clock, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { api, messageOf } from "../shared/api";
import { showDay } from "../shared/dates";
import { Field } from "../shared/Field";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import { Status } from "../shared/Status";
import type { ChecklistSummary } from "../shared/types";
import { FormDialog } from "../shared/FormDialog";
import { Library } from "./Library";
import { LimitFields, limitsIn } from "./LimitFields";
import { PolicyFields, policyIn } from "./PolicyFields";
import { LastChecked, PolicyState } from "./PolicyState";
import { usePolicyChecks } from "./usePolicyChange";

export function ChecklistsPage() {
  const canWrite = hasRole(usePerson(), "specialist", "manager");
  const [adding, setAdding] = useState(false);
  const list = useQuery({
    queryKey: ["checklists"],
    queryFn: () => api<ChecklistSummary[]>("GET", "/checklists"),
  });

  const checks = usePolicyChecks();

  return (
    <div className="page-body">
      <div className="page-head">
        <div>
          <h1>Checklists</h1>
          <p className="soft">What each payer wants to see before a treatment.</p>
          {checks.data && <LastChecked checks={checks.data} />}
        </div>
        {canWrite && (
          <button className="btn main" onClick={() => setAdding(true)}>
            <Plus className="icon" aria-hidden />
            Add a treatment
          </button>
        )}
      </div>
      {list.isError && <Notice tone="bad">{messageOf(list.error)}</Notice>}
      {checks.isError && <Notice tone="bad">{messageOf(checks.error)}</Notice>}
      {list.data?.length === 0 && (
        <div className="table-wrap empty">
          <h2>No checklists yet</h2>
          <p className="soft">Add the first treatment your clinic asks approval for.</p>
        </div>
      )}
      {list.data && list.data.length > 0 && (
        <div className="table-wrap checklists" tabIndex={0} role="region" aria-label="Checklists">
          <table>
            <thead>
              <tr>
                <th scope="col">Treatment</th>
                <th scope="col">Payer</th>
                <th scope="col">Policy</th>
                <th scope="col">In use</th>
                <th scope="col">Open work</th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((row) => (
                <tr key={row.id}>
                  <td>
                    <Link to={`/checklists/${row.id}`}>{row.name}</Link>
                    {!row.has_order_codes && <div className="soft small">No order codes</div>}
                  </td>
                  <td>
                    {row.payer}
                    <div className="soft small">{row.region}</div>
                  </td>
                  <td>
                    {row.policy_code}
                    {checks.data
                      ?.filter((check) => check.checklist_id === row.id)
                      .map((check) => (
                        <div key={check.checklist_id}>
                          <PolicyState check={check} />
                        </div>
                      ))}
                  </td>
                  <td>
                    {row.in_use && row.effective_from ? (
                      <>
                        <Status text={`Version ${row.in_use}`} tone="good" icon={CircleCheck} />
                        <div className="soft small">Since {showDay(row.effective_from)}</div>
                      </>
                    ) : (
                      <span className="soft">Not yet</span>
                    )}
                  </td>
                  <td>
                    {row.open_state === "draft" && (
                      <Status
                        text={`Version ${row.open_number}, draft`}
                        tone="info"
                        icon={CircleDashed}
                      />
                    )}
                    {row.open_state === "in_review" && (
                      <Status
                        text={`Version ${row.open_number}, waiting for approval`}
                        tone="warn"
                        icon={Clock}
                      />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Library canWrite={canWrite} />
      {adding && <AddTreatment onClose={() => setAdding(false)} />}
    </div>
  );
}

function AddTreatment({ onClose }: { onClose: () => void }) {
  const cache = useQueryClient();
  const navigate = useNavigate();

  async function save(values: Record<string, string>) {
    const { name, payer, region, policy_code, policy_title } = values;
    const made = await api<{ id: string }>("POST", "/checklists", {
      name,
      payer,
      region,
      policy_code,
      policy_title,
      policy: policyIn(values),
      ...limitsIn(values),
    });
    await cache.invalidateQueries({ queryKey: ["checklists"] });
    void navigate(`/checklists/${made.id}`);
  }

  return (
    <FormDialog title="Add a treatment" button="Create draft" onSave={save} onClose={onClose}>
      <Field
        name="name"
        label="Treatment and diagnosis"
        maxLength={120}
        help="For example, Botox for chronic migraine"
      />
      <div className="pair">
        <Field name="payer" label="Payer" maxLength={120} />
        <Field name="region" label="Region or plan" maxLength={120} />
      </div>
      <div className="pair">
        <Field name="policy_code" label="Policy number" maxLength={40} />
        <Field name="policy_title" label="Policy title" maxLength={200} />
      </div>
      <PolicyFields />
      <LimitFields />
    </FormDialog>
  );
}
