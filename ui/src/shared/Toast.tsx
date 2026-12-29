import { createContext, use, useCallback, useEffect, useState, type ReactNode } from "react";

const ToastContext = createContext<(text: string) => void>(() => {});

export const useToast = () => use(ToastContext);

const STAYS = 5_000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ text: string } | null>(null);
  const say = useCallback((text: string) => setToast({ text }), []);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), STAYS);
    return () => clearTimeout(timer);
  }, [toast]);

  return (
    <ToastContext value={say}>
      {children}
      <div className={toast ? "toast on" : "toast"} role="status" aria-live="polite">
        {toast?.text}
      </div>
    </ToastContext>
  );
}
