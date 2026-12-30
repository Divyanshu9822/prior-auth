import { CircleCheck, CircleX, Clock, GitCompare, type LucideIcon } from "lucide-react";

import { showTime } from "../shared/dates";
import { Status, type Tone } from "../shared/Status";
import type { PolicyCheck, PolicyChangeState } from "../shared/types";

const STATES: Record<PolicyChangeState, [string, Tone, LucideIcon]> = {
  open: ["Policy changed", "warn", GitCompare],
  in_review: ["Waiting for approval", "info", Clock],
  approved: ["Up to date", "good", CircleCheck],
  rejected: ["Suggestion rejected", "quiet", CircleX],
};

export function PolicyState({ check }: { check: PolicyCheck }) {
  if (check.change && check.change !== "approved") {
    const [text, tone, icon] = STATES[check.change];
    return <Status text={text} tone={tone} icon={icon} />;
  }
  if (!check.watched) return <span className="soft">Check by hand</span>;
  if (check.failed) return <Status text="Could not read, check by hand" tone="warn" icon={Clock} />;
  if (!check.read_at) return <span className="soft">Not checked yet</span>;
  return <Status text="Up to date" tone="good" icon={CircleCheck} />;
}

/** The oldest check counts, so one page that stopped working is not hidden by the others. */
export function LastChecked({ checks }: { checks: PolicyCheck[] }) {
  const read = checks.flatMap((c) => (c.read_at ? [c.read_at] : [])).sort();
  if (!read[0]) return null;
  return <p className="soft small">Medicare's policy pages last checked {showTime(read[0])}</p>;
}
