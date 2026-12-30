import { LoaderCircle } from "lucide-react";
import type { FormEvent } from "react";

import { useStep } from "../background/useBackground";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import type { OpenRequest } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";
import type { Send } from "./useReview";

interface Props {
  data: OpenRequest;
  send: Send;
}

/** Shown before there is a filled checklist to work on. */
export function Starting({ data, send }: Props) {
  const step = useStep(data.request.id);
  if (data.request.status === "new") return <ConfirmNeeded data={data} send={send} />;
  return (
    <div className="page-body narrow">
      <div className="panel stack" role="status">
        <h2 className="with-icon">
          <LoaderCircle className="icon turning" aria-hidden />
          {step ?? "Reading the record"}
        </h2>
        <p className="soft">
          The record is read and searched for each item on the checklist. It carries on when you
          leave this page. The top bar shows when it is done.
        </p>
      </div>
    </div>
  );
}

function ConfirmNeeded({ data, send }: Props) {
  const specialist = hasRole(usePerson(), "specialist");
  const { request } = data;
  const payer = request.payer ?? "this payer";
  const yes = useSubmit(async (event: FormEvent) => {
    const form = new FormData(event.currentTarget as HTMLFormElement);
    await send("/approval-needed", { round: form.get("round") });
  });
  const no = useSubmit(async () => {
    await send("/close", { why: "not_needed" });
  });
  const problem = yes.problem ?? no.problem;

  return (
    <div className="page-body narrow">
      <form className="panel stack" onSubmit={(event) => void yes.submit(event)}>
        <h2>Is {payer} the insurance for this treatment?</h2>
        <p className="soft">
          The order came from the EHR, but the EHR does not clearly show {payer}. Check the
          patient&apos;s insurance first. The record is read only after you confirm.
        </p>
        {problem && <Notice tone="bad">{problem}</Notice>}
        {specialist ? (
          <>
            <div className="field">
              <label htmlFor="round">First or repeat treatment</label>
              <select id="round" name="round" defaultValue={request.round}>
                <option value="first">First treatment</option>
                <option value="repeat">Repeat treatment</option>
              </select>
            </div>
            <div className="actions">
              <button className="btn main" disabled={yes.busy || no.busy}>
                Start the request
              </button>
              <button
                className="btn"
                type="button"
                disabled={yes.busy || no.busy}
                onClick={(event) => void no.submit(event)}
              >
                Close the request
              </button>
            </div>
          </>
        ) : (
          <p className="soft">A specialist can confirm it.</p>
        )}
      </form>
    </div>
  );
}
