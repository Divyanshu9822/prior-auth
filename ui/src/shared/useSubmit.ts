import { useState, type FormEvent } from "react";

import { messageOf } from "./api";

/** Runs a form once at a time and keeps the message when it fails. */
export function useSubmit(action: (event: FormEvent) => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setProblem(null);
    try {
      await action(event);
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setBusy(false);
    }
  }

  return { busy, problem, submit };
}
