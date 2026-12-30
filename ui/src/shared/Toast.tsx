import { createContext, use, useEffect, useState, type ReactNode } from "react";

type Say = (text: string, undo?: () => void) => void;

interface Toast {
  text: string;
  undo?: (() => void) | undefined;
}

interface Toasts {
  /** For what the person just did. Shown at once. */
  say: Say;
  /** For news from the background. Waits, so it never takes away an "Undo". */
  sayNext: (text: string) => void;
}

const ToastContext = createContext<Toasts>({ say: () => {}, sayNext: () => {} });

export const useToast = () => use(ToastContext);

const STAYS = 5_000;
const STAYS_WITH_UNDO = 10_000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toast = toasts[0];
  const [actions] = useState<Toasts>(() => ({
    say: (text, undo) => setToasts((all) => [{ text, undo }, ...all.slice(1)]),
    sayNext: (text) => setToasts((all) => [...all, { text }]),
  }));
  const close = () => setToasts((all) => all.slice(1));

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(close, toast.undo ? STAYS_WITH_UNDO : STAYS);
    return () => clearTimeout(timer);
  }, [toast]);

  return (
    <ToastContext value={actions}>
      {children}
      <div className={toast ? "toast on" : "toast"} role="status" aria-live="polite">
        {toast?.text}
        {toast?.undo && (
          <button
            onClick={() => {
              toast.undo?.();
              close();
            }}
          >
            Undo
          </button>
        )}
      </div>
    </ToastContext>
  );
}
