import { useState, type ReactNode } from "react";

import { Dialog } from "../shared/Dialog";
import { usePerson } from "../shared/session";
import { useSubmit } from "../shared/useSubmit";

interface Props {
  title: string;
  button: string;
  children: ReactNode;
  /** Receives the administrator's own password, which changes to access and clinic settings need. */
  onConfirm: (password: string) => Promise<void>;
  onClose: () => void;
}

export function ConfirmDialog({ title, button, children, onConfirm, onClose }: Props) {
  const me = usePerson();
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

  return (
    <Dialog
      title={title}
      button={button}
      busy={busy}
      problem={problem}
      onSubmit={submit}
      onClose={onClose}
    >
      {children}
      <input type="text" name="username" hidden autoComplete="username" value={me.email} readOnly />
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
          Changes to access and clinic settings always need it.
        </p>
      </div>
    </Dialog>
  );
}
