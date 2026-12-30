import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";

import { BACKGROUND } from "../background/useBackground";
import { api } from "../shared/api";
import { Field } from "../shared/Field";
import { FormDialog } from "../shared/FormDialog";
import { Notice } from "../shared/Notice";
import { usePerson, useSession } from "../shared/session";
import type { ChecklistSummary } from "../shared/types";

export function StartRequest({ onClose }: { onClose: () => void }) {
  const cache = useQueryClient();
  const navigate = useNavigate();
  const { today } = usePerson();
  const { session } = useSession();
  const { data } = useQuery({
    queryKey: ["checklists"],
    queryFn: () => api<ChecklistSummary[]>("GET", "/checklists"),
  });
  const ready = data?.filter((checklist) => checklist.in_use !== null) ?? [];

  async function save(values: Record<string, string>) {
    const { name, born, mrn, checklist_id, round } = values;
    const planned_on = values.planned_on || null;
    const made = await api<{ id: string }>("POST", "/requests", {
      name,
      born,
      mrn,
      checklist_id,
      round,
      planned_on,
    });
    void cache.invalidateQueries({ queryKey: BACKGROUND });
    await cache.invalidateQueries({ queryKey: ["work"] });
    void navigate(`/requests/${made.id}`);
  }

  return (
    <FormDialog title="New request" button="Start request" onSave={save} onClose={onClose}>
      {session.mode === "demo" && <Notice tone="info">This is a demo. Use made-up details.</Notice>}
      {data && ready.length === 0 && (
        <Notice tone="info">
          Approve a checklist first. A request needs one to check against.
        </Notice>
      )}
      <Field name="name" label="Patient's full name" maxLength={120} autoComplete="off" />
      <div className="pair">
        <Field name="born" label="Birth date" type="date" max={today} />
        <Field name="mrn" label="Record number (MRN)" maxLength={30} autoComplete="off" />
      </div>
      <div className="field">
        <label htmlFor="checklist_id">Treatment</label>
        <select id="checklist_id" name="checklist_id" required>
          {ready.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name}, {one.payer} {one.region}
            </option>
          ))}
        </select>
      </div>
      <div className="pair">
        <div className="field">
          <label htmlFor="round">First or repeat treatment</label>
          <select id="round" name="round">
            <option value="first">First treatment</option>
            <option value="repeat">Repeat treatment</option>
          </select>
        </div>
        <Field
          name="planned_on"
          label="Treatment date"
          type="date"
          min={today}
          required={false}
          help="Leave empty if not planned yet"
        />
      </div>
    </FormDialog>
  );
}
