import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, use, useCallback, useEffect, useState, type ReactNode } from "react";

import { api, onSignedOut } from "./api";
import type { Person, Role, Session } from "./types";

export type LeaveReason = "button" | "lock" | "idle";

interface SessionTools {
  session: Session;
  person: Person | null;
  /** Set while the screen is locked, so the same person can come back to the same page. */
  locked: Person | null;
  signIn: (email: string, password: string) => Promise<void>;
  leave: (reason: LeaveReason) => Promise<void>;
  forgetLocked: () => void;
}

const SessionContext = createContext<SessionTools | null>(null);

export function useSession(): SessionTools {
  const tools = use(SessionContext);
  if (!tools) throw new Error("useSession needs a SessionProvider");
  return tools;
}

export function usePerson(): Person {
  const { person } = useSession();
  if (!person) throw new Error("usePerson needs someone signed in");
  return person;
}

export const hasRole = (person: Person, ...roles: Role[]) =>
  roles.some((role) => person.roles.includes(role));

export function SessionProvider({ children, failed }: { children: ReactNode; failed: ReactNode }) {
  const cache = useQueryClient();
  const [locked, setLocked] = useState<Person | null>(null);
  const { data: session, isError } = useQuery({
    queryKey: ["session"],
    queryFn: () => api<Session>("GET", "/session"),
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const person = session?.person ?? null;

  /** Drops everything on the page that came from a patient's record. */
  const clear = useCallback(async () => {
    cache.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    await cache.invalidateQueries({ queryKey: ["session"] });
  }, [cache]);

  useEffect(() => {
    onSignedOut(() => {
      setLocked((current) => current ?? person);
      void clear();
    });
  }, [clear, person]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      await api("POST", "/session", { email, password });
      await cache.invalidateQueries({ queryKey: ["session"] });
      setLocked(null);
    },
    [cache],
  );

  const leave = useCallback(
    async (reason: LeaveReason) => {
      // The screen is covered first, even if the server cannot be reached.
      if (reason !== "button") setLocked(person);
      try {
        await api("DELETE", `/session?reason=${reason}`);
      } catch {
        // The session also ends on the server after 15 idle minutes.
      }
      await clear();
    },
    [clear, person],
  );

  const forgetLocked = useCallback(() => setLocked(null), []);

  if (isError && !session) return failed;
  if (!session) return null;
  return (
    <SessionContext value={{ session, person, locked, signIn, leave, forgetLocked }}>
      {children}
    </SessionContext>
  );
}
