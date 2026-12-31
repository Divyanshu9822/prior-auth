import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, CircleDashed, Clock } from "lucide-react";
import { useState } from "react";

import { api, messageOf } from "../shared/api";
import { showTime } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { Status, type Tone } from "../shared/Status";
import { useSubmit } from "../shared/useSubmit";
import { useToast } from "../shared/Toast";
import { EhrForm } from "./EhrForm";
import { KEY, type Connection, type Look } from "./ehr";

const ASK_AGAIN_MS = 2000;

const KINDS = {
  oracle: "Oracle Health",
  standard: "Standard FHIR (US Core)",
  simulated: "Simulated EHR",
};

const STATUS: Record<Connection["status"], [string, Tone, typeof Clock]> = {
  not_set_up: ["Not set up", "quiet", CircleDashed],
  not_tested: ["Not tested yet", "quiet", CircleDashed],
  connected: ["Connected", "good", CircleCheck],
  not_connected: ["Not connected", "bad", CircleAlert],
};

const TEST: Record<string, string> = {
  connected: "The app read from the EHR.",
  answered: "The EHR answered. There is no patient or order code to try a read with yet.",
  simulated: "The simulated EHR answered.",
  no_answer: "The EHR did not answer. Check the address, or try again later.",
  sign_in_failed:
    "The EHR refused the sign-in. Check the client ID, and that the EHR's team added the public key.",
  no_access: "The EHR did not allow the read. Check the address and the app's access.",
  not_fhir: "The address answered, but not as a FHIR R4 server. Check the address.",
  read_failed: "The EHR answered, but the read failed. Check the group or patient IDs.",
  not_allowed: "This server may not connect to that address. Ask the person who manages it.",
  settings_wrong: "The settings are not right. Check the address and the key.",
};

const ORDERS: Record<string, string> = {
  all: "All orders were checked.",
  part: "Some records could not be read.",
  none: "The EHR did not answer.",
};

const UNFINISHED = "It could not finish. Try again.";

export function EhrConnection() {
  const cache = useQueryClient();
  const { data, error } = useQuery({
    queryKey: KEY,
    queryFn: ({ client }) =>
      api<Connection>("GET", "/clinic/ehr", undefined, !!client.getQueryData(KEY)),
    refetchInterval: ({ state }) => (state.data?.testing ? ASK_AGAIN_MS : false),
  });
  const { busy, problem, submit } = useSubmit(async () => {
    await api("POST", "/clinic/ehr/test");
    await cache.invalidateQueries({ queryKey: KEY });
  });

  const [editing, setEditing] = useState(false);
  const { say } = useToast();

  if (data && editing)
    return (
      <EhrForm
        now={data}
        onSaved={async () => {
          await cache.invalidateQueries({ queryKey: KEY });
          setEditing(false);
        }}
        onDisconnected={async () => {
          await cache.invalidateQueries({ queryKey: KEY });
          setEditing(false);
          say("The EHR was disconnected.");
        }}
        onClose={() => setEditing(false)}
      />
    );

  return (
    <section className="panel stack settings" aria-labelledby="ehr-connection">
      <div className="page-head">
        <div className="connection-title">
          <h2 id="ehr-connection">EHR connection</h2>
          {data && <ShownStatus now={data} />}
        </div>
        {data && (
          <form className="actions" onSubmit={submit}>
            <button
              type="button"
              className={data.kind ? "btn" : "btn main"}
              disabled={data.testing !== null}
              onClick={() => setEditing(true)}
            >
              {data.kind ? "Edit" : "Set up"}
            </button>
            {data.kind && (
              <button className="btn" disabled={busy || data.testing !== null}>
                Test connection
              </button>
            )}
          </form>
        )}
      </div>
      {error && <Notice tone="bad">{messageOf(error)}</Notice>}
      {problem && <Notice tone="bad">{problem}</Notice>}
      {data?.refused && !data.testing && (
        <Notice tone="bad">
          <p>
            The new settings did not work, so they are not in use.{" "}
            {TEST[data.refused.outcome] ?? UNFINISHED}
          </p>
          <p className="connection-address">Tried: {data.refused.settings.url}</p>
        </Notice>
      )}
      {data && <Details now={data} />}
    </section>
  );
}

function Details({ now }: { now: Connection }) {
  if (!now.kind) return <p className="soft">No EHR is connected. The team adds files by hand.</p>;
  const demo = now.kind === "simulated";
  return (
    <>
      <div>
        <p className="connection-name">{KINDS[now.kind]}</p>
        <p className="soft connection-address">
          {demo ? "This demo plays its own EHR and never connects to a real one." : now.address}
        </p>
      </div>
      <ul className="looks">
        <Result name="Connection test" look={now.test} words={TEST} none="Not tested yet." />
        {!demo && (
          <Result
            name="Check for new orders"
            look={now.orders}
            words={ORDERS}
            none="Runs every hour, once a checklist has order codes."
          />
        )}
      </ul>
      {!demo && (
        <p className="soft connection-note">
          {now.source === "server"
            ? "The app only reads from the EHR. This connection is set on the server."
            : "The app only reads from the EHR."}
        </p>
      )}
    </>
  );
}

function ShownStatus({ now }: { now: Connection }) {
  const [text, tone, icon] = STATUS[now.status];
  return (
    <div role="status">
      {now.testing ? (
        <Status
          text={now.testing_new ? "Testing the new settings" : "Testing"}
          tone="info"
          icon={Clock}
        />
      ) : (
        <Status text={text} tone={tone} icon={icon} />
      )}
    </div>
  );
}

const WORKED = ["connected", "answered", "simulated", "all"];

function Result({
  name,
  look,
  words,
  none,
}: {
  name: string;
  look: Look | null;
  words: Record<string, string>;
  none: string;
}) {
  const [Icon, tone] = !look
    ? [CircleDashed, "soft"]
    : WORKED.includes(look.outcome)
      ? [CircleCheck, "good"]
      : [CircleAlert, look.outcome === "part" ? "warn" : "bad"];
  return (
    <li>
      <Icon className={`icon ${tone}`} aria-hidden />
      <div>
        <p className="look-name">{name}</p>
        <p className="soft">{look ? (words[look.outcome] ?? UNFINISHED) : none}</p>
      </div>
      {look && <span className="soft num look-time">{showTime(look.at)}</span>}
    </li>
  );
}
