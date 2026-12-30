import {
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleMinus,
  CircleX,
  Clock,
  type LucideIcon,
} from "lucide-react";

import { fromToday, plusDays, showDay } from "../shared/dates";
import type { Tone } from "../shared/Status";
import type { Status, WorkItem } from "../shared/types";

/** Used until a request has a checklist, which names the payer. */
const payerOf = (r: WorkItem) => r.payer ?? "the payer";

type Badge = [text: string, tone: Tone, icon: LucideIcon];

const BADGES: Record<Status, Badge> = {
  new: ["New", "info", CircleDashed],
  searching: ["In progress", "info", CircleDashed],
  needs_review: ["In review", "info", CircleDashed],
  waiting_for_doctor: ["Waiting for doctor", "quiet", Clock],
  ready: ["Ready to send", "good", CircleCheck],
  sent: ["Waiting for decision", "quiet", Clock],
  approved: ["Approved", "good", CircleCheck],
  partly_approved: ["Partly approved", "warn", CircleAlert],
  not_approved: ["Not approved", "bad", CircleX],
  rejected: ["Form rejected", "bad", CircleX],
  closed: ["Closed", "quiet", CircleMinus],
};

export const badgeOf = (r: WorkItem): Badge =>
  r.ends_too_early ? ["Approval ends too early", "bad", CircleAlert] : BADGES[r.status];

const BEFORE_SENDING: Status[] = [
  "new",
  "searching",
  "needs_review",
  "waiting_for_doctor",
  "ready",
  "not_approved",
  "rejected",
];

/** The last day that still leaves the payer its full time to decide before the treatment. */
export function sendBy(r: WorkItem): string | null {
  return r.planned_on && r.answer_days !== null && BEFORE_SENDING.includes(r.status)
    ? plusDays(r.planned_on, -r.answer_days)
    : null;
}

function waitedText(days: number): string {
  if (days === 0) return "Asked today";
  return `Asked ${days} working ${days === 1 ? "day" : "days"} ago`;
}

function openItems(r: WorkItem): string {
  const parts: [number, string][] = [
    [r.missing, "missing"],
    [r.unclear, "unclear"],
    [r.not_met, "not met"],
    [r.to_confirm, "to confirm"],
    [r.with_doctor, "with the doctor"],
  ];
  return parts
    .filter(([n]) => n > 0)
    .map(([n, what]) => `${n} ${what}`)
    .join(", ");
}

/** What the person has to do, and one line that explains why. */
export function nextStep(r: WorkItem, today: string): [step: string, why: string] {
  const valid = r.last_valid_day ? showDay(r.last_valid_day) : "";
  if (r.ends_too_early) return ["Move the treatment or send again", `Approval ends ${valid}`];
  switch (r.status) {
    case "new":
      return ["Check the insurance", `The EHR does not clearly show ${payerOf(r)}`];
    case "searching":
      return ["Search in progress", "You'll get a message when it's done"];
    case "closed":
      return ["No action needed", "This request is closed"];
    case "ready":
      return ["Build and send the package", "Every item is confirmed"];
    case "sent": {
      const due = plusDays(r.sent_on ?? today, r.answer_days ?? 0);
      return [
        `Record the decision from ${payerOf(r)}`,
        `Due ${showDay(due)}, ${fromToday(today, due)}`,
      ];
    }
    case "approved":
    case "partly_approved":
      return ["No action needed", `Valid until ${valid}`];
    case "not_approved":
    case "rejected":
      return ["Fix and resubmit", `See the reason from ${payerOf(r)}`];
    case "waiting_for_doctor":
      return [
        r.remind ? "Remind the doctor" : "Wait for the doctor's note",
        waitedText(r.waited ?? 0),
      ];
    case "needs_review":
      return [
        r.missing + r.unclear + r.not_met > 0 ? "Resolve the open items" : "Confirm the findings",
        openItems(r),
      ];
  }
}
