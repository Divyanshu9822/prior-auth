import { CircleCheck, Download, FileText } from "lucide-react";
import type { FormEvent } from "react";

import { showDay, showTime } from "../shared/dates";
import { Field } from "../shared/Field";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import { useToast } from "../shared/Toast";
import type { OpenRequest } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import { METHODS } from "../shared/words";
import { isDone } from "./itemWords";
import type { Tab } from "./RequestPage";
import type { Send } from "./useReview";

interface Props {
  data: OpenRequest;
  send: Send;
  onTab: (tab: Tab) => void;
}

export function PackageTab({ data, send, onTab }: Props) {
  const specialist = hasRole(usePerson(), "specialist");
  const { request, items, submission } = data;
  const built = data.package;
  const open = items.filter((item) => !isDone(item)).length;
  const ready = request.status === "ready";
  const build = useSubmit(async () => {
    await send("/package");
  });

  if (!built && !ready)
    return (
      <div className="page-body narrow">
        <div className="panel stack">
          <h2>The package is not ready</h2>
          <p className="soft">
            {items.length === 0
              ? "This request has no checklist yet."
              : `${open} ${open === 1 ? "item still needs" : "items still need"} an answer. The package holds only what is confirmed.`}
          </p>
          <div>
            <button className="btn main" onClick={() => onTab("checklist")}>
              Go to the checklist
            </button>
          </div>
        </div>
      </div>
    );
  const file = built && `/api/requests/${request.id}/package/${built.number}`;
  const buildButton = specialist && ready && (
    <button
      className={`btn ${built?.current ? "" : "main"}`}
      disabled={build.busy}
      onClick={(event) => void build.submit(event)}
    >
      {built ? "Build it again" : "Build the package"}
    </button>
  );
  if (!built)
    return (
      <div className="page-body narrow">
        <div className="panel stack">
          <h2>Ready to build the package</h2>
          <p className="soft">
            The package is one PDF: the request details, an index that shows where each proof is,
            and only the pages that prove them.
          </p>
          {build.problem && <Notice tone="bad">{build.problem}</Notice>}
          <div>{buildButton || "A specialist can build it now."}</div>
        </div>
      </div>
    );

  const stale = ready && !built.current;
  return (
    <div className="package">
      <nav className="thumbs" aria-label="Pages in the package">
        <ol>
          {built.outline.map((title, n) => (
            <li key={n}>
              <button
                onClick={() => document.getElementById(`package-page-${n + 1}`)?.scrollIntoView()}
              >
                <FileText className="icon" aria-hidden />
                <span>
                  <span className="soft small">Page {n + 1}</span>
                  <br />
                  {title}
                </span>
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <div className="pdf" tabIndex={0} role="group" aria-label="Package pages">
        {Array.from({ length: built.pages }, (_, n) => (
          <img
            key={`${built.id}:${n}`}
            id={`package-page-${n + 1}`}
            src={`${file}/pages/${n + 1}`}
            alt={`Package page ${n + 1} of ${built.pages}`}
            loading="lazy"
          />
        ))}
      </div>
      <aside className="send-side" aria-label="Send the package">
        {stale && (
          <Notice tone="bad">
            Something changed after this package was built. Build it again before you send it.
          </Notice>
        )}
        {build.problem && <Notice tone="bad">{build.problem}</Notice>}
        <div>
          <h2>{submission ? "What was sent" : "Before you send"}</h2>
          <ul className="ticks">
            {[
              "Every item is confirmed or marked as not needed",
              "Every page passed the patient check",
              `${built.pages} pages, only what is needed`,
            ].map((line) => (
              <li key={line}>
                <CircleCheck className="icon" aria-hidden />
                <span>{line}</span>
              </li>
            ))}
          </ul>
          <p className="soft small built">
            Built by {built.built_by}, {showTime(built.built_at)}
          </p>
        </div>
        {specialist && !stale && (
          <div className="stack">
            <a className="btn" href={`${file}/file`} download>
              <Download className="icon" aria-hidden />
              Download the PDF
            </a>
            <p className="soft small">
              It holds patient information. Keep the copy where your clinic allows, and delete it
              after sending.
            </p>
          </div>
        )}
        {buildButton}
        {submission && (
          <Notice tone="info">
            Sent {showDay(submission.sent_on)} by {METHODS[submission.method]}, recorded by{" "}
            {submission.recorded_by}.
          </Notice>
        )}
        {specialist && ready && !stale && <SendForm data={data} send={send} onTab={onTab} />}
      </aside>
    </div>
  );
}

function SendForm({ data, send, onTab }: Props) {
  const { say } = useToast();
  const { today } = usePerson();
  const { busy, problem, submit } = useSubmit(async (event: FormEvent) => {
    const form = new FormData(event.currentTarget as HTMLFormElement);
    await send("/submission", {
      method: form.get("method"),
      sent_on: form.get("sent_on"),
      expedited: form.get("expedited") === "on",
    });
    say(`Marked as sent: ${data.request.name}`);
    onTab("decision");
  });
  return (
    <form className="stack" aria-label="After you send it" onSubmit={(event) => void submit(event)}>
      <div>
        <h2>After you send it</h2>
        <p className="soft">
          You send the package yourself. Record it here so the decision is tracked.
        </p>
      </div>
      {problem && <Notice tone="bad">{problem}</Notice>}
      <div className="field">
        <label htmlFor="method">How was it sent?</label>
        <select id="method" name="method">
          <option value="portal">Payer's portal</option>
          <option value="fax">Fax</option>
          <option value="mail">Mail</option>
          <option value="esmd">Electronic submission (esMD)</option>
        </select>
      </div>
      <Field name="sent_on" label="Sent on" type="date" max={today} defaultValue={today} />
      <label className="tick">
        <input type="checkbox" name="expedited" />I asked for an expedited (faster) decision
      </label>
      <div>
        <button className="btn main" disabled={busy}>
          Mark as sent
        </button>
      </div>
    </form>
  );
}
