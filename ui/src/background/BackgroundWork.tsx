import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, LoaderCircle, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";

import { api } from "../shared/api";
import { useToast } from "../shared/Toast";
import type { Background } from "../shared/types";
import { BACKGROUND, readBackground, stepText } from "./useBackground";

const WHILE_RUNNING = 2_000;
const WHILE_QUIET = 10_000;

const NOTHING: Background = { running: [], ended: [], usual_seconds: null };

/** In the top bar of every page, so nobody has to stay on a screen to see how far things are. */
export function BackgroundWork() {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const { data = NOTHING } = useQuery({
    queryKey: BACKGROUND,
    queryFn: readBackground,
    refetchInterval: ({ state }) => (state.data?.running.length ? WHILE_RUNNING : WHILE_QUIET),
  });
  useNews(data);

  const patients = data.running.filter((one) => one.request_id).length;
  const failed = data.ended.filter((one) => one.failed).length;
  const [text, Icon, look] = buttonFor(patients, failed, data.running.length > 0);

  return (
    <>
      <button className={`bar-button working ${look}`} popoverTarget="background" title={text}>
        <Icon className={look === "busy" ? "icon turning" : "icon"} aria-hidden />
        <span className={look ? undefined : "hidden-label"}>{text}</span>
      </button>
      <div
        id="background"
        className="drop background"
        popover="auto"
        ref={panel}
        role="region"
        aria-label="Background work"
        onToggle={(event) => setOpen(event.newState === "open")}
      >
        {open && <List data={data} onChoose={() => panel.current?.hidePopover()} />}
      </div>
    </>
  );
}

function buttonFor(patients: number, failed: number, busy: boolean): [string, LucideIcon, string] {
  if (patients) return [`Working on ${patients}`, LoaderCircle, "busy"];
  if (failed) return [`${failed} ${failed === 1 ? "needs" : "need"} you`, CircleAlert, "bad"];
  if (busy) return ["Working", LoaderCircle, "busy"];
  return ["No background work", CircleCheck, ""];
}

function List({ data, onChoose }: { data: Background; onChoose: () => void }) {
  const ids = [...data.running, ...data.ended].flatMap((one) => one.request_id ?? []).sort();
  const names = useQuery({
    queryKey: ["background", "patients", ids],
    queryFn: () => api<Record<string, string>>("GET", "/background/patients"),
    enabled: ids.length > 0,
    placeholderData: (before) => before,
  }).data;
  const nameOf = (id: string) => (
    <Link to={`/requests/${id}`} onClick={onChoose}>
      {names?.[id] ?? "Open the request"}
    </Link>
  );

  const nothing = data.running.length + data.ended.length === 0;
  return (
    <>
      <h2>Background work</h2>
      <p className="soft small">
        {nothing
          ? "No work is running right now."
          : "It carries on when you leave the page or sign out."}
      </p>
      <ul hidden={nothing}>
        {data.running.map((one) => (
          <li key={one.request_id ?? one.step}>
            <LoaderCircle
              className={one.state === "running" ? "icon turning" : "icon soft"}
              aria-hidden
            />
            <div>
              {one.request_id && nameOf(one.request_id)}
              <div className="soft small num">{stepText(one, data.usual_seconds)}</div>
            </div>
          </li>
        ))}
        {data.ended.map((one) => (
          <li key={one.request_id}>
            {one.failed ? (
              <CircleAlert className="icon bad" aria-hidden />
            ) : (
              <CircleCheck className="icon good" aria-hidden />
            )}
            <div>
              {nameOf(one.request_id)}
              <div className="soft small">
                {one.failed
                  ? "Could not finish. Search again, or add the proof yourself."
                  : "Done, ready to review"}
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

/** Brings the lists up to date when a step ends, and says so to someone on another page. */
function useNews(data: Background) {
  const cache = useQueryClient();
  const { sayNext } = useToast();
  const { pathname } = useLocation();
  const before = useRef<Background>(NOTHING);

  useEffect(() => {
    const steps = ({ running }: Background) =>
      running.map((one) => `${one.request_id}:${one.step}`).join();
    if (steps(before.current) === steps(data)) return;
    const wasRunning = new Set(before.current.running.map((one) => one.request_id));
    before.current = data;
    void cache.invalidateQueries({ queryKey: ["work"] });

    const elsewhere = data.ended.filter(
      (one) => wasRunning.has(one.request_id) && pathname !== `/requests/${one.request_id}`,
    );
    const failed = elsewhere.some((one) => one.failed);
    if (elsewhere.length)
      sayNext(
        failed
          ? "A request could not be finished. Open it to continue."
          : `${elsewhere.length === 1 ? "A request is" : `${elsewhere.length} requests are`} ready to review.`,
      );
  }, [data, cache, sayNext, pathname]);
}
