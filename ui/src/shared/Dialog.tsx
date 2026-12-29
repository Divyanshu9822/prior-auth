import { useEffect, useRef, type FormEvent, type ReactNode } from "react";

import { Notice } from "./Notice";

interface Props {
  title: string;
  button: string;
  busy: boolean;
  problem: string | null;
  children: ReactNode;
  onSubmit: (event: FormEvent) => Promise<void>;
  onClose: () => void;
}

/** A form in a window over the page. The browser keeps the keyboard inside it. */
export function Dialog({ title, button, busy, problem, children, onSubmit, onClose }: Props) {
  const box = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = box.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog ref={box} aria-labelledby="dialog-title" onCancel={onClose}>
      <form
        className="stack"
        onSubmit={(event) => {
          // A form around the window must not be sent too.
          event.stopPropagation();
          void onSubmit(event);
        }}
      >
        <h2 id="dialog-title">{title}</h2>
        {problem && <Notice tone="bad">{problem}</Notice>}
        {children}
        <div className="actions">
          <button className="btn main" disabled={busy}>
            {button}
          </button>
          <button className="btn" type="button" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </dialog>
  );
}
