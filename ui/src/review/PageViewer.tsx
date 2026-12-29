import { useQuery } from "@tanstack/react-query";
import { CircleAlert } from "lucide-react";
import { useState } from "react";

import { api, messageOf } from "../shared/api";
import { showDay } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson, useSession } from "../shared/session";
import type { Doc, WorkItem } from "../shared/types";
import { signedBy } from "./itemWords";

interface Props {
  requestId: string;
  request: WorkItem;
  documents: Doc[];
  open: { document_id: string; page: number } | null;
  quote: string;
  chosen: string;
  canUse: boolean;
  onOpen: (document: string, page: number) => void;
  onChoose: (words: string) => void;
  onUse: () => void;
}

export function PageViewer(props: Props) {
  const { documents, open, chosen, canUse, onOpen, onUse } = props;
  const doc = documents.find((one) => one.id === open?.document_id);
  if (!open || !doc)
    return (
      <section className="viewer" aria-label="Source page">
        <p className="soft page-body">No pages in the record yet.</p>
      </section>
    );
  const pages = documents.flatMap((one) =>
    Array.from({ length: one.pages }, (_, n) => ({ one, page: n + 1 })),
  );

  return (
    <section className="viewer" aria-label="Source page">
      <div className="bar">
        <label className="hidden-label" htmlFor="page">
          Page to show
        </label>
        <select
          id="page"
          value={`${open.document_id}:${open.page}`}
          onChange={(event) => {
            const [id = "", page] = event.target.value.split(":");
            onOpen(id, Number(page));
          }}
        >
          {pages.map(({ one, page }) => (
            <option key={`${one.id}:${page}`} value={`${one.id}:${page}`}>
              {one.title}
              {one.written_on && `, ${showDay(one.written_on)}`}
              {one.pages > 1 && `, page ${page}`}
            </option>
          ))}
        </select>
        {canUse && doc.usable === "yes" && (
          <button className="btn" disabled={!chosen} onClick={onUse}>
            Use selected words
          </button>
        )}
      </div>
      <div className="desk" tabIndex={0} role="group" aria-label="Page text">
        {doc.usable === "wrong_patient" ? (
          <Covered key={doc.id} {...props} doc={doc} page={open.page} />
        ) : (
          <Sheet {...props} doc={doc} page={open.page} />
        )}
      </div>
    </section>
  );
}

function Covered(props: Props & { doc: Doc; page: number }) {
  const specialist = hasRole(usePerson(), "specialist");
  const [shown, setShown] = useState(false);
  if (shown)
    return (
      <>
        <Notice tone="bad">
          Different patient. Report it so the page can be filed correctly in the EHR.
        </Notice>
        <Sheet {...props} />
      </>
    );
  return (
    <div className="sheet cover">
      <CircleAlert className="icon" aria-hidden />
      <h2>This page may belong to someone else</h2>
      <p>
        The name and birth date do not match {props.request.name}. Open it only if you need to
        check. Opening it is recorded.
      </p>
      {specialist && (
        <button className="btn" onClick={() => setShown(true)}>
          Open to check
        </button>
      )}
    </div>
  );
}

function Sheet({
  requestId,
  request,
  doc,
  page,
  quote,
  onChoose,
}: Props & { doc: Doc; page: number }) {
  const { session } = useSession();
  const { data, error } = useQuery({
    queryKey: ["page", doc.id, page],
    queryFn: () =>
      api<{ body: string }>("GET", `/requests/${requestId}/documents/${doc.id}/pages/${page}`),
    staleTime: Infinity,
  });
  if (error) return <Notice tone="bad">{messageOf(error)}</Notice>;
  if (!data) return null;
  const at = quote ? data.body.indexOf(quote) : -1;
  const choose = () => onChoose(window.getSelection()?.toString().trim() ?? "");

  return (
    <article className="sheet">
      {doc.usable === "yes" && (
        <div className="who">
          <span>
            Patient: <strong>{request.name}</strong>
          </span>
          <span>Born: {showDay(request.born)}</span>
          <span>MRN: {request.mrn}</span>
        </div>
      )}
      <h2>
        {doc.title}
        {doc.written_on && `, ${showDay(doc.written_on)}`}
      </h2>
      <p className="text" onMouseUp={choose} onKeyUp={choose}>
        {at < 0 ? (
          data.body
        ) : (
          <>
            {data.body.slice(0, at)}
            <mark>{quote}</mark>
            {data.body.slice(at + quote.length)}
          </>
        )}
      </p>
      <p className="sign">{doc.signed === "yes" ? signedBy(doc) : <strong>Not signed</strong>}</p>
      {session.mode === "demo" && <p className="made-up">Made up. Not a real patient record.</p>}
    </article>
  );
}
