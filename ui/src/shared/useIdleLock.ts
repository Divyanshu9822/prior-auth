import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { api } from "./api";
import { useSession } from "./session";

const LOCK_AFTER = 15 * 60_000;
const STAY_SIGNED_IN = 4 * 60_000;
const CHECK_EVERY = 5_000;
const SIGNS_OF_LIFE = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

/** Locks after 15 minutes without a click, key or scroll, and tells the server while someone reads. */
export function useIdleLock() {
  const { person, leave } = useSession();
  const cache = useQueryClient();
  const active = person !== null;

  useEffect(() => {
    if (!active) return;
    let lastActive = Date.now();
    let lastTold = Date.now();

    const lockIfIdle = () => {
      if (Date.now() - lastActive < LOCK_AFTER) return false;
      lastActive = Infinity;
      void leave("idle");
      return true;
    };
    const alive = () => {
      // A laptop that slept past the limit locks before the first click counts.
      if (lockIfIdle()) return;
      lastActive = Date.now();
      if (lastActive - lastTold < STAY_SIGNED_IN) return;
      lastTold = lastActive;
      void cache.fetchQuery({ queryKey: ["session"], queryFn: () => api("GET", "/session") });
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
