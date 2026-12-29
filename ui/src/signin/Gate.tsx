import { ShieldCheck } from "lucide-react";
import type { ReactNode } from "react";

/** The frame around every page shown before someone is signed in. */
export function Gate({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="gate" id="main">
      <div className="gate-brand">
        <ShieldCheck className="icon" aria-hidden />
        Prior Authorization
      </div>
      <section className="card">
        <h1>{title}</h1>
        {children}
      </section>
    </main>
  );
}
