import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ConfirmDialog } from "../people/ConfirmDialog";
import { api, messageOf } from "../shared/api";
import { Field } from "../shared/Field";
import { Notice } from "../shared/Notice";
import { useToast } from "../shared/Toast";
import { EhrConnection } from "./EhrConnection";

interface Clinic {
  name: string;
  remind_after_days: number;
  keep_days: number | null;
}

const YEAR = 365;

export function ClinicPage() {
  const clinic = useQuery({
    queryKey: ["clinic"],
    queryFn: () => api<Clinic>("GET", "/clinic"),
  });
  return (
    <div className="page-body clinic">
      <div className="page-head">
        <div>
          <h1>Clinic settings</h1>
          {clinic.data && <p className="soft">{clinic.data.name}</p>}
        </div>
      </div>
      {clinic.isError && <Notice tone="bad">{messageOf(clinic.error)}</Notice>}
      {clinic.data && <SettingsForm key={JSON.stringify(clinic.data)} now={clinic.data} />}
      <EhrConnection />
    </div>
  );
}

function SettingsForm({ now }: { now: Clinic }) {
  const cache = useQueryClient();
  const { say } = useToast();
  const [deletes, setDeletes] = useState(now.keep_days !== null);
  const [wanted, setWanted] = useState<Omit<Clinic, "name"> | null>(null);

  async function save(confirm: string) {
    await api("PUT", "/clinic", { ...wanted, confirm });
    await cache.invalidateQueries({ queryKey: ["clinic"] });
    say("Settings saved.");
  }

  return (
    <>
      <form
        className="panel stack settings"
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const years = Number(form.get("keep-years"));
          setWanted({
            remind_after_days: Number(form.get("remind-after")),
            keep_days: deletes ? years * YEAR : null,
          });
        }}
      >
        <Field
          name="remind-after"
          label="Remind the authorization team about a doctor's answer after"
          help="In working days. Weekends and the clinic's closed days do not count."
          type="number"
          min={1}
          max={30}
          defaultValue={now.remind_after_days}
        />
        <fieldset className="field">
          <legend>Patient data after the last request closes</legend>
          <label className="tick">
            <input type="radio" name="keep" checked={!deletes} onChange={() => setDeletes(false)} />
            Keep it
          </label>
          <label className="tick">
            <input type="radio" name="keep" checked={deletes} onChange={() => setDeletes(true)} />
            Delete it after a number of years
          </label>
        </fieldset>
        {deletes && (
          <Field
            name="keep-years"
            label="Years to keep it"
            help="Use your clinic's own rule for keeping records. The EHR keeps its own copy."
            type="number"
            min={1}
            max={100}
            defaultValue={now.keep_days ? Math.ceil(now.keep_days / YEAR) : 7}
          />
        )}
        <div>
          <button className="btn main">Save settings</button>
        </div>
      </form>
      {wanted && (
        <ConfirmDialog
          title="Save the clinic settings?"
          button="Save settings"
          onConfirm={save}
          onClose={() => setWanted(null)}
        >
          {wanted.keep_days ? (
            <p>
              Patients whose last request closed more than {wanted.keep_days / YEAR}{" "}
              {wanted.keep_days === YEAR ? "year" : "years"} ago will be deleted within a day, with
              their files. This cannot be undone. The activity log stays.
            </p>
          ) : (
            <p>No patient data will be deleted.</p>
          )}
        </ConfirmDialog>
      )}
    </>
  );
}
