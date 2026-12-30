import { useQuery } from "@tanstack/react-query";
import { CircleAlert, ZoomIn, ZoomOut } from "lucide-react";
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
  isClosest: boolean;
  canUse: boolean;
  onOpen: (document: string, page: number) => void;
  onChoose: (words: string) => void;
  onUse: () => void;
  onAdd: (() => void) | null;
}

export function PageViewer(props: Props) {
  const { documents, open, chosen, canUse, onOpen, onUse, onAdd } = props;
  const [zoom, setZoom] = useState(100);
  const doc = documents.find((one) => one.id === open?.document_id);
  if (!open || !doc)
    return (
      <section className="viewer" aria-label="Source page">
        <div className="page-body stack">
          <p className="soft">No pages in the record yet.</p>
          {onAdd && (
            <div>
              <button className="btn" onClick={onAdd}>
                Add a file
              </button>
            </div>
          )}
        </div>
      </section>
    );
  const pages = documents.flatMap((one) =>
    Array.from({ length: Math.max(one.pages, 1) }, (_, n) => ({ one, page: n + 1 })),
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
        <button
          className="btn square"
          aria-label="Zoom out"
          disabled={zoom <= 80}
          onClick={() => setZoom(zoom - 20)}
        >
          <ZoomOut className="icon" aria-hidden />
        </button>
        <button
          className="btn square"
          aria-label="Zoom in"
          disabled={zoom >= 160}
          onClick={() => setZoom(zoom + 20)}
        >
          <ZoomIn className="icon" aria-hidden />
        </button>
        {onAdd && (
          <button className="btn" onClick={onAdd}>
            Add a file
          </button>
        )}
        {canUse && doc.usable === "yes" && !doc.covered.includes(open.page) && (
          <button className="btn" disabled={!chosen} onClick={onUse}>
            Use selected words
          </button>
        )}
      </div>
      <div className={`desk zoom-${zoom}`} tabIndex={0} role="group" aria-label="Page text">
        {doc.usable === "wrong_patient" ||
        (doc.usable === "yes" && doc.covered.includes(open.page)) ? (
          <Covered key={`${doc.id}:${open.page}`} {...props} doc={doc} page={open.page} />
        ) : doc.usable === "checking" ? (
          <Notice tone="info">
            Checking that this file is about {props.request.name}. This takes a few seconds.
          </Notice>
        ) : doc.usable === "unreadable" ? (
          <Notice tone="bad">
            The words in this file could not be read, so it cannot be used as proof. A scan or a
            photo needs a version with real text for now.
          </Notice>
        ) : (
          <>
            {props.isClosest && (
              <Notice tone="info">
                Closest match in the record. It does not answer the question.
              </Notice>
            )}
            <Sheet {...props} doc={doc} page={open.page} />
          </>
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
          This page does not name {props.request.name}. If it is about someone else, report it so it
          can be filed correctly.
        </Notice>
        <Sheet {...props} />
      </>
    );
  return (
    <div className="sheet cover">
      <CircleAlert className="icon" aria-hidden />
      <h2>This page may belong to someone else</h2>
      <p>
        It does not show the name and birth date of {props.request.name}, so it cannot be used as
        proof. Open it only if you need to check. Opening it is recorded.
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
  const [picture, setPicture] = useState(false);
  const { data, error } = useQuery({
    queryKey: ["page", doc.id, page],
    queryFn: () =>
      api<{ body: string; has_picture: boolean }>(
        "GET",
        `/requests/${requestId}/documents/${doc.id}/pages/${page}`,
      ),
    staleTime: Infinity,
  });
  if (error) return <Notice tone="bad">{messageOf(error)}</Notice>;
  if (!data) return null;
  const at = quote ? data.body.indexOf(quote) : -1;
  const choose = () => onChoose(window.getSelection()?.toString().trim() ?? "");

  return (
    <article className="sheet">
      {doc.usable === "yes" && !doc.covered.includes(page) && (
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
      {data.has_picture && (
        <div className="views" role="group" aria-label="Show the page as">
          <button aria-pressed={!picture} onClick={() => setPicture(false)}>
            Text
          </button>
          <button aria-pressed={picture} onClick={() => setPicture(true)}>
            Picture
          </button>
        </div>
      )}
      {picture && (
        <img
          src={`/api/requests/${requestId}/documents/${doc.id}/pages/${page}/picture`}
          alt={`${doc.title}, page ${page}. The text view has the same words.`}
        />
      )}
      <p className="text" hidden={picture} onMouseUp={choose} onKeyUp={choose}>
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
