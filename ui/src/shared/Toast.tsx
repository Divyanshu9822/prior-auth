import { createContext, use, useCallback, useEffect, useState, type ReactNode } from "react";

type Say = (text: string, undo?: () => void) => void;

const ToastContext = createContext<Say>(() => {});

export const useToast = () => use(ToastContext);

const STAYS = 5_000;
const STAYS_WITH_UNDO = 10_000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string; undo?: () => void } | null>(null);
  const say = useCallback<Say>((text, undo) => setToast(undo ? { text, undo } : { text }), []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), toast.undo ? STAYS_WITH_UNDO : STAYS);
    return () => clearTimeout(timer);
  }, [toast]);

  return (
    <ToastContext value={say}>
      {children}
      <div className={toast ? "toast on" : "toast"} role="status" aria-live="polite">
        {toast?.text}
        {toast?.undo && (
          <button
            onClick={() => {
              toast.undo?.();
              setToast(null);
            }}
          >
            Undo
          </button>
        )}
      </div>
    </ToastContext>
  );
}
