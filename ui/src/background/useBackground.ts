import { useQuery } from "@tanstack/react-query";

import { api } from "../shared/api";
import type { Background, Running } from "../shared/types";

export const BACKGROUND = ["background", "steps"];

export const readBackground = () => api<Background>("GET", "/background", undefined, true);

/** Reads what the top bar last heard. Only the top bar asks again by itself. */
export function useBackground() {
  const { data } = useQuery({ queryKey: BACKGROUND, queryFn: readBackground, staleTime: Infinity });
  return data;
}

/** What is happening to one request right now, or nothing. */
export function useStep(id: string): string | undefined {
  const now = useBackground();
  const one = now?.running.find((running) => running.request_id === id);
  return one && stepText(one, now?.usual_seconds ?? null);
}

export function stepText(one: Running, usual: number | null): string {
  const line = one.ahead > 0 ? `, ${one.ahead} ahead` : "";
  switch (one.step) {
    case "read":
      return {
        waiting: `Waiting to read the record${line}`,
        running: "Reading the record",
        again: "Could not read the record, trying again",
      }[one.state];
    case "check":
      if (one.state === "again") return "Could not check a file, trying again";
      return one.total > 1 ? `Checking files, ${one.done} of ${one.total} done` : "Checking a file";
    case "search":
      return {
        waiting: `Waiting to search for proof${line}`,
        running: `Searching for proof${usualText(usual)}`,
        again: "The search did not work, trying again",
      }[one.state];
    case "orders":
      return one.state === "again"
        ? "Could not look for new orders, trying again"
        : "Looking for new orders in the EHR";
    case "suggest":
      return "Comparing a policy change with a checklist";
  }
}

function usualText(seconds: number | null): string {
  if (seconds === null || seconds < 30) return "";
  const minutes = Math.max(1, Math.round(seconds / 60));
  return `, usually about ${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
}
