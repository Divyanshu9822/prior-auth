import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, use, useCallback, useEffect, useState, type ReactNode } from "react";

import { api, ApiError, onSignedOut } from "./api";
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

/** Set until the server confirms a sign-out. A reload or another tab then finishes it first. */
const SIGN_OUT_OWED = "sign-out-owed";

async function finishSignOut() {
  const reason = localStorage.getItem(SIGN_OUT_OWED);
  if (!reason) return;
  try {
    await api("DELETE", `/session?reason=${reason}`);
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) throw error;
  }
  localStorage.removeItem(SIGN_OUT_OWED);
}

export async function readSession(): Promise<Session> {
  await finishSignOut();
  return api<Session>("GET", "/session");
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
    queryFn: readSession,
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const person = session?.person ?? null;

  /** Drops the person and everything that came from a patient's record, without asking the server. */
  const forget = useCallback(() => {
    void cache.cancelQueries();
    cache.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" });
    cache.setQueryData<Session>(["session"], (now) => now && { ...now, person: null });
  }, [cache]);

  const lock = useCallback(() => {
    setLocked((current) => current ?? person);
    forget();
  }, [forget, person]);

  useEffect(() => {
    onSignedOut(lock);
    const inAnotherTab = (event: StorageEvent) => {
      if (event.key === SIGN_OUT_OWED && event.newValue) lock();
    };
    addEventListener("storage", inAnotherTab);
    return () => removeEventListener("storage", inAnotherTab);
  }, [lock]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      await finishSignOut();
      await api("POST", "/session", { email, password });
      await cache.invalidateQueries({ queryKey: ["session"] });
      setLocked(null);
    },
    [cache],
  );

  const leave = useCallback(
    async (reason: LeaveReason) => {
      // The screen is covered first. If the server cannot be reached, the sign-out stays owed.
      localStorage.setItem(SIGN_OUT_OWED, reason);
      if (reason === "button") forget();
      else lock();
      await cache.invalidateQueries({ queryKey: ["session"] });
    },
    [cache, forget, lock],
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
