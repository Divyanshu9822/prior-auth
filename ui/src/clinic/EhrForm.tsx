import { useState } from "react";

import { ConfirmDialog } from "../people/ConfirmDialog";
import { api } from "../shared/api";
import { Field } from "../shared/Field";
import { Notice } from "../shared/Notice";
import { EhrKey } from "./EhrKey";
import type { Connection, Kind, Wiring } from "./ehr";

interface Props {
  now: Connection;
  onSaved: () => Promise<void>;
  onDisconnected: () => Promise<void>;
  onClose: () => void;
}

/** What was typed last comes back, so a small mistake needs only a small change. */
function start(now: Connection): Wiring {
  const kind: Kind = now.kind === "standard" ? "standard" : "oracle";
  const empty = { kind, url: now.address, token_url: "", client_id: "", group: "", patients: [] };
  return now.refused?.settings ?? now.settings ?? empty;
}

const list = (text: string) => text.split(/[\s,]+/).filter(Boolean);

export function EhrForm({ now, onSaved, onDisconnected, onClose }: Props) {
  const [first] = useState(() => start(now));
  const [kind, setKind] = useState<Kind>(first.kind);
  const [signsIn, setSignsIn] = useState(first.token_url !== "" || !now.kind);
  const [wanted, setWanted] = useState<Wiring | null>(null);
  const [leaving, setLeaving] = useState(false);
  const demo = now.kind === "simulated";

  return (
    <section className="panel stack settings" aria-labelledby="ehr-form">
      <h2 id="ehr-form">{now.kind ? "Edit the EHR connection" : "Set up the EHR connection"}</h2>
      {demo && (
        <Notice tone="info">
          You can look around here, but the demo never connects to a real EHR, so nothing can be
          saved.
        </Notice>
      )}
      <form
        className="stack"
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const text = (name: string) => String(form.get(name) ?? "").trim();
          setWanted({
            kind,
            url: text("ehr-url"),
            token_url: text("token-url"),
            client_id: text("client-id"),
            group: text("group"),
            patients: list(text("patients")),
          });
        }}
      >
        <div className="field">
          <label htmlFor="ehr-kind">EHR</label>
          <select id="ehr-kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
            <option value="oracle">Oracle Health</option>
            <option value="standard">Another EHR that follows US Core</option>
          </select>
        </div>
        <Field
          name="ehr-url"
          label="EHR address"
          type="url"
          maxLength={500}
          placeholder="https://"
          defaultValue={first.url}
          help={
            now.hosts.length
              ? `The FHIR R4 address. This server may connect only to ${now.hosts.join(", ")}.`
              : "The FHIR R4 address from the EHR's team. It must start with https."
          }
        />

        <fieldset className="field">
          <legend>Sign-in</legend>
          <label className="tick">
            <input
              type="radio"
              name="sign-in"
              checked={signsIn}
              onChange={() => setSignsIn(true)}
            />
            Sign in with a key, for a hospital&apos;s own EHR
          </label>
          <label className="tick">
            <input
              type="radio"
              name="sign-in"
              checked={!signsIn}
              onChange={() => setSignsIn(false)}
            />
            No sign-in, for a public test server
          </label>
        </fieldset>
        {signsIn && (
          <div className="stack part">
            <EhrKey made={now.key} demo={demo} />
            <Field
              name="client-id"
              label="Client ID"
              help="The EHR's team gives you this when they register the app."
              maxLength={200}
              autoComplete="off"
              defaultValue={first.client_id}
            />
            <Field
              name="token-url"
              label="Sign-in address"
              help="Often called the token URL."
              type="url"
              maxLength={500}
              placeholder="https://"
              defaultValue={first.token_url}
            />
          </div>
        )}

        {kind === "oracle" && (
          <fieldset className="field">
            <legend>Patients to check for new orders</legend>
            <p className="soft small">
              Oracle Health lists orders one patient at a time. Patients with a request are always
              checked. Add others here.
            </p>
            <div className="stack part">
              <Field
                name="group"
                label="Group ID (optional)"
                help="A patient list that is kept in the EHR."
                required={false}
                pattern="[A-Za-z0-9.\-]{1,64}"
                title="Letters, numbers, dots and dashes"
                autoComplete="off"
                defaultValue={first.group}
              />
              <Field
                name="patients"
                label="Patient IDs (optional)"
                help="The EHR's own IDs, with commas between them."
                required={false}
                pattern="[A-Za-z0-9.\-,\s]*"
                title="Letters, numbers, dots and dashes, with commas between the IDs"
                autoComplete="off"
                defaultValue={first.patients.join(", ")}
              />
            </div>
          </fieldset>
        )}

        <div className="actions">
          <button className="btn main" disabled={demo || (signsIn && !now.key)}>
            Test and save
          </button>
          <button className="btn" type="button" onClick={onClose}>
            Cancel
          </button>
          {now.source === "screen" && (
            <button className="btn plain leave" type="button" onClick={() => setLeaving(true)}>
              Disconnect
            </button>
          )}
        </div>
      </form>

      {wanted && (
        <ConfirmDialog
          title="Test and save these settings?"
          button="Test and save"
          onConfirm={async (confirm) => {
            await api("POST", "/clinic/ehr", { ...wanted, confirm });
            await onSaved();
          }}
          onClose={() => setWanted(null)}
        >
          <p>
            The app tests the settings first and uses them only if the test works.
            {now.kind && " Until then, the current connection stays in use."}
          </p>
          {now.address && now.address !== wanted.url.replace(/\/+$/, "") && (
            <p>
              The address is new, so every patient will be matched again by record number, name and
              birth date.
            </p>
          )}
        </ConfirmDialog>
      )}
      {leaving && (
        <ConfirmDialog
          title="Disconnect the EHR?"
          button="Disconnect"
          onConfirm={async (confirm) => {
            await api("POST", "/clinic/ehr/disconnect", { confirm });
            await onDisconnected();
          }}
          onClose={() => setLeaving(false)}
        >
          <p>
            {now.has_server_connection
              ? "The app will use the connection that is set on the server instead."
              : "The app stops looking for new orders and notes. The team can still add files by hand."}{" "}
            Everything already saved stays.
          </p>
        </ConfirmDialog>
      )}
    </section>
  );
}
