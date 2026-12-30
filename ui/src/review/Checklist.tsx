import { useRef, useState } from "react";

import type { Item, OpenRequest } from "../shared/types";
import { Finding } from "./Finding";
import { ItemList } from "./ItemList";
import { isDone, isWaiting } from "./itemWords";
import { PageViewer } from "./PageViewer";
import type { Send } from "./useReview";

/** What a person can do with the open item, besides confirming it. */
export type Form = "ask" | "wrong" | "not_needed" | "proof" | "file" | null;

/** Where the open page is, and the words chosen on it. */
export interface Place {
  document_id: string;
  page: number;
  quote: string;
}

const firstOpen = (items: Item[]) =>
  items.find((item) => !isDone(item) && !isWaiting(item)) ?? items.find((item) => !isDone(item));

export function Checklist({ data, send }: { data: OpenRequest; send: Send }) {
  const { items, documents } = data;
  const [itemId, setItemId] = useState(() => (firstOpen(items) ?? items[0])?.id);
  const [proofId, setProofId] = useState<string | null>(null);
  const [form, setForm] = useState<Form>(null);
  const [opened, setOpened] = useState<{ document_id: string; page: number } | null>(null);
  const [chosen, setChosen] = useState("");

  const onScreen = useRef(itemId);

  const item = items.find((one) => one.id === itemId) ?? items[0];
  if (!item)
    return (
      <div className="page-body">
        <p className="soft">This request has no checklist yet.</p>
      </div>
    );
  const proof = item.proofs.find((one) => one.id === proofId) ?? item.proofs[0];
  const near = documents.some((doc) => doc.id === item.closest?.document_id && doc.usable === "yes")
    ? item.closest
    : null;
  const anywhere = documents.find((doc) => doc.usable === "yes");
  const open =
    opened ??
    (proof?.document_id
      ? { document_id: proof.document_id, page: proof.page ?? 1 }
      : (near ?? (anywhere && { document_id: anywhere.id, page: 1 })));
  const onProofPage = open?.document_id === proof?.document_id && open?.page === proof?.page;

  function show(next: Item) {
    onScreen.current = next.id;
    setItemId(next.id);
    setProofId(null);
    setForm(null);
    setOpened(null);
    setChosen("");
  }

  /** After an item is finished, the next open one is shown, unless the person already moved on. */
  function finished(answer: OpenRequest, stay: boolean) {
    if (onScreen.current !== item?.id) return;
    const next = stay ? undefined : firstOpen(answer.items);
    const same = answer.items.find((one) => one.id === item?.id);
    const target = next ?? same;
    if (target) show(target);
  }

  return (
    <div className="review">
      <ItemList items={items} current={item.id} onOpen={show} />
      <Finding
        key={item.id}
        item={item}
        data={data}
        proof={proof}
        form={form}
        place={open ? { ...open, quote: chosen } : null}
        send={send}
        onForm={setForm}
        onProof={(id) => {
          setProofId(id);
          setOpened(null);
        }}
        onFinished={finished}
        onReturn={(answer, id) => {
          const undone = answer.items.find((one) => one.id === id);
          if (undone) show(undone);
        }}
        onAdded={(document_id) => {
          setForm(null);
          setOpened({ document_id, page: 1 });
        }}
      />
      <PageViewer
        requestId={data.request.id}
        request={data.request}
        documents={documents}
        open={open ?? null}
        quote={onProofPage ? (proof?.quote ?? "") : ""}
        chosen={chosen}
        isClosest={
          !isDone(item) && near?.document_id === open?.document_id && near?.page === open?.page
        }
        canUse={data.can_edit && !isDone(item)}
        onOpen={(document_id, page) => {
          setOpened({ document_id, page });
          setChosen("");
        }}
        onChoose={setChosen}
        onUse={() => setForm("proof")}
        onAdd={data.can_edit ? () => setForm("file") : null}
      />
    </div>
  );
}
