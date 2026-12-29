import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { readSession, useSession } from "./session";

const LOCK_AFTER = 15 * 60_000;
const STAY_SIGNED_IN = 4 * 60_000;
const CHECK_EVERY = 5_000;
/** Shared between tabs, so a forgotten tab does not lock the one in use. */
const LAST_ACTIVE = "last-active";
const SIGNS_OF_LIFE = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

/** Locks after 15 minutes without a click, key or scroll, and tells the server while someone reads. */
export function useIdleLock() {
  const { person, leave } = useSession();
  const cache = useQueryClient();
  const active = person !== null;

  useEffect(() => {
    if (!active) return;
    let lastTold = Date.now();
    let done = false;
    localStorage.setItem(LAST_ACTIVE, String(lastTold));

    const lockIfIdle = () => {
      if (done) return true;
      if (Date.now() - Number(localStorage.getItem(LAST_ACTIVE)) < LOCK_AFTER) return false;
      done = true;
      void leave("idle");
      return true;
    };
    const alive = () => {
      // A laptop that slept past the limit locks before the first click counts.
      if (lockIfIdle()) return;
      const now = Date.now();
      localStorage.setItem(LAST_ACTIVE, String(now));
      if (now - lastTold < STAY_SIGNED_IN) return;
      lastTold = now;
      void cache.fetchQuery({ queryKey: ["session"], queryFn: readSession });
    };

    const timer = setInterval(lockIfIdle, CHECK_EVERY);
    for (const sign of SIGNS_OF_LIFE) addEventListener(sign, alive, { passive: true });
    document.addEventListener("visibilitychange", lockIfIdle);
    return () => {
      clearInterval(timer);
      for (const sign of SIGNS_OF_LIFE) removeEventListener(sign, alive);
      document.removeEventListener("visibilitychange", lockIfIdle);
    };
  }, [active, cache, leave]);
}
