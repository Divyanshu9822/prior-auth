import type { FormEvent, ReactNode } from "react";

import { Dialog } from "../shared/Dialog";
import { useSubmit } from "../shared/useSubmit";

interface Props {
  title: string;
  button: string;
  children: ReactNode;
  onSave: (values: Record<string, string>) => Promise<void>;
  onClose: () => void;
}

export function FormDialog({ title, button, children, onSave, onClose }: Props) {
  const { busy, problem, submit } = useSubmit(async (event: FormEvent) => {
    const values: Record<string, string> = {};
    new FormData(event.currentTarget as HTMLFormElement).forEach((value, name) => {
      values[name] = String(value);
    });
    await onSave(values);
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
    </Dialog>
  );
}
