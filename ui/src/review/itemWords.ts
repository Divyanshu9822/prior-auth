import {
  Circle,
  CircleAlert,
  CircleCheck,
  CircleMinus,
  CircleX,
  Clock,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";

import type { Tone } from "../shared/Status";
import type { Doc, Item, ItemStatus } from "../shared/types";

type Badge = [text: string, tone: Tone, icon: LucideIcon];

const BADGES: Record<ItemStatus, Badge> = {
  found: ["To confirm", "info", Circle],
  not_met: ["Not met", "bad", CircleX],
  unclear: ["Unclear", "warn", TriangleAlert],
  missing: ["Missing", "bad", CircleAlert],
  could_not_check: ["Could not check", "warn", TriangleAlert],
  not_needed: ["Not needed", "quiet", CircleMinus],
};

export const isDone = (item: Item) => item.settled_by !== null || item.status === "not_needed";

/** Asked, and no newer page suggests an answer yet. */
export const isWaiting = (item: Item) => item.question !== null && !item.answered;

export function badgeOf(item: Item): Badge {
  if (item.status === "not_needed") return BADGES.not_needed;
  if (item.settled_by) return ["Confirmed", "good", CircleCheck];
  if (isWaiting(item)) return ["Waiting for doctor", "quiet", Clock];
  return BADGES[item.status];
}

export const signedBy = (doc: Doc) =>
  doc.signed === "yes" ? `Signed by ${doc.author ?? "the author"}` : "Not signed";

/** Why the search could not settle an item by itself. */
export function reasonFor(item: Item, documents: Doc[]): string {
  const pages = item.proofs.map((proof) => documents.find((doc) => doc.id === proof.document_id));
  if (item.status === "missing") return "Not found in the record";
  if (item.status === "not_met") return "The record does not meet this rule";
  if (item.status === "could_not_check")
    return item.looked_in.length > 0
      ? "Part of the record could not be read"
      : "The record was not searched for this";
  if (pages.length > 0 && pages.every((doc) => doc?.signed !== "yes"))
    return "The note is not signed";
  if (
    item.proofs.length > 0 &&
    item.proofs.every((proof, n) => pages[n]?.scanned.includes(proof.page ?? 0))
  )
    return "Read from a scan, so compare the words with the picture";
  if (pages.length > 1) return "The pages do not agree";
  if (documents.some((doc) => doc.usable === "wrong_patient"))
    return "One of the pages may belong to someone else";
  return "The record is not clear";
}

/** Names the topics only. It must not hint at the rule, or mention approval or payment. */
export function questionFor(items: Item[]): string {
  const ask = (item: Item) =>
    `Please review the record for this topic, and correct or complete it if needed: ${item.title}.`;
  const end = "If this is not known or cannot be determined, please say so.";
  const [first] = items;
  if (items.length === 1 && first) return `${ask(first)} ${end}`;
  return `${items.map((item, n) => `${n + 1}. ${ask(item)}`).join("\n\n")}\n\n${end}`;
}
