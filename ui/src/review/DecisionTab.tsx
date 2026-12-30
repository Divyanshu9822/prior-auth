import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";

import { api } from "../shared/api";
import { daysBetween, fromToday, plusDays, showDay } from "../shared/dates";
import { Area, Field } from "../shared/Field";
import { FormDialog } from "../shared/FormDialog";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import { useToast } from "../shared/Toast";
import type { Decision, OpenRequest, Outcome } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { CLOSED, METHODS } from "../shared/words";
import type { Tab } from "./RequestPage";
import type { Send } from "./useReview";

interface Props {
  data: OpenRequest;
  send: Send;
  onTab: (tab: Tab) => void;
}

const OUTCOMES: Record<Outcome, string> = {
  approved: "Approved",
  partly_approved: "Partly approved",
  not_approved: "Not approved",
  rejected: "Form rejected, not reviewed",
};

export function DecisionTab({ data, send, onTab }: Props) {
  const specialist = hasRole(usePerson(), "specialist");
  const { request, decision, previous, next_id } = data;
  const [asking, setAsking] = useState<"date" | "close" | null>(null);
  const refused = request.status === "not_approved" || request.status === "rejected";

  return (
    <div className="page-body narrow">
      <div className="stack">
        {next_id && (
          <Notice tone="info">
            A resubmission replaced this request.{" "}
            <Link to={`/requests/${next_id}`}>Open the resubmission</Link>
          </Notice>
        )}
        {decision ? (
          <Answer data={data} decision={decision} />
        ) : request.status === "sent" ? (
          <Waiting data={data} send={send} canSave={specialist} />
        ) : (
          <div className="panel">
            <h2>No decision yet</h2>
            <p className="soft">The payer's decision is recorded here after the package is sent.</p>
          </div>
        )}
        {refused && specialist && <NextTry data={data} />}
        {previous && (
          <div className="panel stack">
            <h2>The earlier submission</h2>
            <Facts
              rows={[
                ["Decision", `${OUTCOMES[previous.outcome]}, ${showDay(previous.decided_on)}`],
                ["Reason in the letter", previous.reasons],
                ["Tracking number (UTN)", previous.tracking_number],
              ]}
            />
            <div>
              <Link to={`/requests/${previous.id}`} state="decision">
                Open the earlier submission
              </Link>
            </div>
          </div>
        )}
        {specialist && request.status !== "closed" && (
          <div className="actions">
            <button className="btn" onClick={() => setAsking("date")}>
              Change the treatment date
            </button>
            <button className="btn" onClick={() => setAsking("close")}>
              Close the request
            </button>
          </div>
        )}
      </div>
      {asking === "date" && (
        <ChangeDate data={data} send={send} onTab={onTab} onClose={() => setAsking(null)} />
      )}
      {asking === "close" && <CloseRequest send={send} onClose={() => setAsking(null)} />}
    </div>
  );
}

function Facts({ rows }: { rows: [string, string | null | undefined][] }) {
  return (
    <dl className="facts">
      {rows
        .filter(([, value]) => value)
        .map(([name, value]) => (
          <div className="fact" key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
    </dl>
  );
}

function Answer({ data, decision }: { data: OpenRequest; decision: Decision }) {
  const { request, submission } = data;
  const end = decision.last_valid_day;
  const late = end && request.planned_on ? daysBetween(end, request.planned_on) : 0;
  const good = decision.outcome === "approved" || decision.outcome === "partly_approved";
  return (
    <>
      {!good ? (
        <Notice tone="bad">
          <strong>
            {OUTCOMES[decision.outcome]} on {showDay(decision.decided_on)}.
          </strong>{" "}
          {request.status !== "closed" && "You can fix the reason and resubmit."}
        </Notice>
      ) : late > 0 && end ? (
        <Notice tone="bad">
          <strong>
            The treatment is {late} {late === 1 ? "day" : "days"} after the approval ends.
          </strong>{" "}
          Move it to {showDay(end)} or earlier, or start a new request.
        </Notice>
      ) : (
        <Notice tone="good">
          <strong>
            {request.planned_on
              ? "The treatment is inside the approved time."
              : "Approved. Plan the treatment before the approval ends."}
          </strong>
        </Notice>
      )}
      <div className="panel">
        <Facts
          rows={[
            ["Decision", OUTCOMES[decision.outcome]],
            [good ? "Note" : "Reason in the letter", decision.reasons],
            ["Tracking number (UTN)", decision.tracking_number],
            [
              "Sent",
              submission && `${showDay(submission.sent_on)}, by ${METHODS[submission.method]}`,
            ],
            ["Decided", showDay(decision.decided_on)],
            ["Last valid day", end && showDay(end)],
            ["Treatment date", request.planned_on && showDay(request.planned_on)],
            ["Recorded by", decision.recorded_by],
          ]}
        />
      </div>
    </>
  );
}

function Waiting({ data, send, canSave }: { data: OpenRequest; send: Send; canSave: boolean }) {
  const { say } = useToast();
  const { today } = usePerson();
  const { request, submission } = data;
  const [outcome, setOutcome] = useState<Outcome>("approved");
  const { busy, problem, submit } = useSubmit(async (event: FormEvent) => {
    const form = new FormData(event.currentTarget as HTMLFormElement);
    await send("/decision", {
      outcome,
      decided_on: form.get("decided_on"),
      tracking_number: form.get("tracking_number"),
      reasons: form.get("reasons"),
    });
    say(`Decision saved: ${OUTCOMES[outcome]}`);
  });
  if (!submission) return null;
  const due = plusDays(submission.sent_on, request.answer_days ?? 0);
  return (
    <div className="panel stack">
      <div>
        <h2>Waiting for {request.payer}</h2>
        <p>
          Sent {showDay(submission.sent_on)} by {METHODS[submission.method]}.{" "}
          {submission.expedited
            ? "An expedited decision was requested."
            : `The decision is due ${showDay(due)}, ${fromToday(today, due)}.`}
        </p>
      </div>
      {canSave && (
        <form className="stack" aria-label="The decision" onSubmit={(event) => void submit(event)}>
          {problem && <Notice tone="bad">{problem}</Notice>}
          <div className="pair">
            <div className="field">
              <label htmlFor="outcome">The payer's decision</label>
              <select
                id="outcome"
                value={outcome}
                onChange={(event) => setOutcome(event.target.value as Outcome)}
              >
                {Object.entries(OUTCOMES).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <Field
              name="decided_on"
              label="Date on the letter"
              type="date"
              min={submission.sent_on}
              max={today}
              defaultValue={today}
            />
          </div>
          <Field
            name="tracking_number"
            label="Tracking number (UTN)"
            maxLength={60}
            autoComplete="off"
            required={outcome !== "rejected"}
            help="The number in the payer's letter. The claim needs it."
          />
          {outcome !== "approved" && (
            <Area
              name="reasons"
              label="Reason in the letter"
              rows={4}
              maxLength={2000}
              help="Copy the payer's own words"
            />
          )}
          <div>
            <button className="btn main" disabled={busy}>
              Save decision
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function NextTry({ data }: { data: OpenRequest }) {
  const cache = useQueryClient();
  const navigate = useNavigate();
  const { busy, problem, submit } = useSubmit(async (event: FormEvent) => {
    const form = new FormData(event.currentTarget as HTMLFormElement);
    const { id, version } = data.request;
    const made = await api<{ id: string }>("POST", `/requests/${id}/next-try`, {
      version,
      items: form.getAll("item"),
    });
    await cache.invalidateQueries({ queryKey: ["work"] });
    void cache.invalidateQueries({ queryKey: ["request", id] });
    void navigate(`/requests/${made.id}`);
  });
  return (
    <form
      className="panel stack"
      aria-label="Start a resubmission"
      onSubmit={(event) => void submit(event)}
    >
      <div>
        <h2>Start a resubmission</h2>
        <p className="soft">
          Choose the items named in the letter. They reopen, and all other items stay confirmed.
          What was sent and this decision are kept as they are.
        </p>
      </div>
      {problem && <Notice tone="bad">{problem}</Notice>}
      <fieldset className="choices">
        <legend>Items to look at again</legend>
        {data.items
          .filter((item) => item.status !== "not_needed")
          .map((item) => (
            <label className="tick" key={item.id}>
              <input type="checkbox" name="item" value={item.id} />
              {item.title}
            </label>
          ))}
      </fieldset>
      <div>
        <button className="btn main" disabled={busy}>
          Start a resubmission
        </button>
      </div>
    </form>
  );
}

function ChangeDate({ data, send, onClose }: Props & { onClose: () => void }) {
  const { say } = useToast();
  const { today } = usePerson();
  return (
    <FormDialog
      title="Change the treatment date"
      button="Save date"
      onClose={onClose}
      onSave={async ({ planned_on }) => {
        await send("/planned-date", { planned_on });
        say("Treatment date changed.");
      }}
    >
      <Field
        name="planned_on"
        label="Treatment date"
        type="date"
        min={today}
        defaultValue={data.request.planned_on ?? ""}
        help="This changes the date here only. Change the appointment in your scheduling system too."
      />
    </FormDialog>
  );
}

function CloseRequest({ send, onClose }: { send: Send; onClose: () => void }) {
  const { say } = useToast();
  return (
    <FormDialog
      title="Close this request?"
      button="Close request"
      onClose={onClose}
      onSave={async ({ why }) => {
        await send("/close", { why });
        say("Request closed.");
      }}
    >
      <p>It leaves the work list. Everything in it is kept, and it cannot be opened for changes.</p>
      <div className="field">
        <label htmlFor="why">Reason</label>
        <select id="why" name="why">
          {Object.entries(CLOSED).map(([id, text]) => (
            <option key={id} value={id}>
              {text.charAt(0).toUpperCase() + text.slice(1)}
            </option>
          ))}
        </select>
      </div>
    </FormDialog>
  );
}
