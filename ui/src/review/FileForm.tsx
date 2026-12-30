import { useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";

import { BACKGROUND } from "../background/useBackground";
import { api } from "../shared/api";
import { Field } from "../shared/Field";
import { usePerson, useSession } from "../shared/session";
import { Box } from "./forms";

interface Props {
  requestId: string;
  onAdded: (document: string) => void;
  onCancel: () => void;
}

const SAMPLES = {
  note: "Faxed clinic note, signed",
  other_patient: "Fax for a different patient",
  scan: "Scanned clinic note, signed",
  unreadable: "Scan with no readable text",
};

export function FileForm({ requestId, onAdded, onCancel }: Props) {
  const cache = useQueryClient();
  const { session } = useSession();
  const { today } = usePerson();
  const demo = session.mode === "demo";

  async function save(event: FormEvent) {
    const form = new FormData(event.currentTarget as HTMLFormElement);
    const made = demo
      ? await api<{ id: string }>("POST", `/requests/${requestId}/sample-files`, {
          kind: form.get("kind"),
        })
      : await api<{ id: string }>("POST", `/requests/${requestId}/documents`, form);
    void cache.invalidateQueries({ queryKey: BACKGROUND });
    await cache.invalidateQueries({ queryKey: ["request", requestId] });
    onAdded(made.id);
  }

  return (
    <Box title="Add a file" button="Add file" onCancel={onCancel} onSave={save}>
      {demo ? (
        <div className="field">
          <label htmlFor="kind">Sample file</label>
          <select id="kind" name="kind">
            {Object.entries(SAMPLES).map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
          <p className="soft small">
            The demo takes only these samples, so no real record can be added by mistake.
          </p>
        </div>
      ) : (
        <>
          <Field
            name="file"
            label="File"
            type="file"
            accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff"
            help="PDF, JPG, PNG or TIFF, up to 25 MB and 100 pages"
          />
          <Field
            name="title"
            label="What is it?"
            maxLength={120}
            placeholder="Outside clinic note"
          />
          <div className="pair">
            <Field name="written_on" label="Date on the page" type="date" max={today} />
            <Field name="author" label="Written by" maxLength={120} required={false} />
          </div>
          <label className="tick">
            <input type="checkbox" name="signed" value="true" />I checked that the clinician signed
            it
          </label>
        </>
      )}
      <p className="soft small">
        The file is checked for this patient's name and birth date before it can be used.
      </p>
    </Box>
  );
}
