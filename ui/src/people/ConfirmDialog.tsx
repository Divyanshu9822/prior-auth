import { useEffect, useRef, useState, type ReactNode } from "react";

import { Notice } from "../shared/Notice";
import { usePerson } from "../shared/session";
import { useSubmit } from "../shared/useSubmit";

interface Props {
  title: string;
  button: string;
  children: ReactNode;
  /** Receives the administrator's own password, which every change to access needs. */
  onConfirm: (password: string) => Promise<void>;
  onClose: () => void;
}

export function ConfirmDialog({ title, button, children, onConfirm, onClose }: Props) {
  const me = usePerson();
  const box = useRef<HTMLDialogElement>(null);
  const [password, setPassword] = useState("");
  const { busy, problem, submit } = useSubmit(async () => {
    try {
      await onConfirm(password);
    } catch (error) {
      setPassword("");
      throw error;
    }
    onClose();
  });

  useEffect(() => {
    const dialog = box.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog ref={box} aria-labelledby="confirm-title" onCancel={onClose}>
      <form className="stack" onSubmit={(event) => void submit(event)}>
        <h2 id="confirm-title">{title}</h2>
        {children}
        {problem && <Notice tone="bad">{problem}</Notice>}
        <input type="hidden" autoComplete="username" value={me.email} readOnly />
        <div className="field">
          <label htmlFor="confirm-password">Your password</label>
          <input
            id="confirm-password"
            type="password"
            autoComplete="current-password"
            aria-describedby="confirm-help"
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          <p className="soft small" id="confirm-help">
            Changes to someone's access always need it.
          </p>
        </div>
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
