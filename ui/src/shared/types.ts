export type Role = "specialist" | "manager" | "administrator";

export interface Person {
  id: string;
  name: string;
  email: string;
  clinic: string;
  roles: Role[];
  today: string;
}

export interface DemoAccounts {
  password: string;
  people: { name: string; email: string; roles: Role[] }[];
}

export interface Session {
  mode: "demo" | "real";
  person: Person | null;
  /** What the worker can do here. Sent only to someone signed in. */
  reads_ehr?: boolean;
  searches?: boolean;
  demo?: DemoAccounts;
}

export interface Colleague {
  id: string;
  name: string;
  roles: Role[];
  /** Only administrators receive these two. */
  email?: string;
  active?: boolean;
}

export type View = "todo" | "waiting" | "approved" | "all";

export type Status =
  | "new"
  | "searching"
  | "needs_review"
  | "waiting_for_doctor"
  | "ready"
  | "sent"
  | "approved"
  | "partly_approved"
  | "not_approved"
  | "rejected"
  | "closed";

export interface WorkItem {
  id: string;
  name: string;
  born: string;
  mrn: string;
  status: Status;
  /** From the checklist the request uses. Empty until it has one. */
  treatment_name: string | null;
  payer: string | null;
  answer_days: number | null;
  round: "first" | "repeat";
  is_retry: boolean;
  planned_on: string | null;
  sent_on: string | null;
  last_valid_day: string | null;
  ends_too_early: boolean;
  waited: number | null;
  remind: boolean;
  owner: string | null;
  assigned_to: string | null;
  version: number;
  missing: number;
  unclear: number;
  not_met: number;
  to_confirm: number;
  with_doctor: number;
}

export interface WorkPage {
  requests: WorkItem[];
  counts: Record<Exclude<View, "all">, number>;
  next: { due: string; id: string } | null;
}

export type Area = "request" | "access" | "checklist" | "account";

export interface Entry {
  id: number;
  at: string;
  area: Area;
  action: string;
  result: "ok" | "refused" | "failed";
  actor_kind: "user" | "job" | "system";
  actor: string | null;
  target: string | null;
  patient: string | null;
  mrn: string | null;
}

export type AppliesTo = "first" | "repeat" | "both";

export interface ChecklistSummary {
  id: string;
  name: string;
  payer: string;
  region: string;
  policy_code: string;
  in_use: number | null;
  effective_from: string | null;
  open_state: "draft" | "in_review" | null;
  open_number: number | null;
  has_order_codes: boolean;
}

export type PolicyChangeState = "open" | "in_review" | "approved" | "rejected";

export interface PolicyCheck {
  checklist_id: string;
  /** False when the policy is not on a page the system may read. */
  watched: boolean;
  read_at: string | null;
  failed: boolean;
  change: PolicyChangeState | null;
}

/** Words of the policy, and whether the other version lacks them. */
export type TextPiece = [text: string, changed: boolean];

export interface PolicySuggestion {
  id: string;
  made_by: "ai" | "person";
  action: "add" | "edit" | "retire";
  item_key: string | null;
  title: string | null;
  current_wording: string | null;
  suggested_wording: string | null;
  policy_quote: string;
  state: "open" | "accepted" | "changed" | "rejected";
  final_wording: string | null;
  decided_by: string | null;
}

export interface PolicyChange {
  policy_version_id: string;
  state: PolicyChangeState;
  before_label: string;
  label: string;
  effective_from: string;
  source_url: string;
  changes: { before: TextPiece[]; after: TextPiece[] }[];
  payer_note: string[];
  suggestions: PolicySuggestion[];
}

export interface Rule {
  id: string;
  key: string;
  section: string;
  title: string;
  wording: string;
  /** The payer's own sentence, when someone copied it. */
  policy_quote: string | null;
  applies_to: AppliesTo;
  retired: boolean;
  policy_label: string;
  source_url: string;
}

export interface ChecklistVersion {
  id: string;
  number: number;
  state: "draft" | "in_review" | "approved";
  effective_from: string | null;
  answer_days: number;
  approval_days: number;
  written_by: string;
  approved_by: string | null;
  i_wrote_some: boolean;
  rules: Rule[];
}

export interface Checklist {
  id: string;
  name: string;
  payer: string;
  region: string;
  policy_code: string;
  policy_title: string;
  /** "system|code" of the EHR orders that mean this treatment. */
  order_codes: string[];
  versions: ChecklistVersion[];
}

export interface LibraryItem {
  id: string;
  name: string;
  payer: string;
  region: string;
  covers: string;
  edition: number;
  policy_code: string;
  rules: number;
  /** The clinic's own checklist that started from this one. */
  checklist_id: string | null;
  newer: boolean;
}

export interface Overview {
  figures: { todo: number; waiting: number; due_soon: number; ends_too_early: number };
  weeks: { week: string; approved: number; not_yet: number }[];
  people: { id: string; name: string; todo: number; waiting: number; due_soon: number }[];
  next: WorkItem[];
}

export type ItemStatus =
  "found" | "not_met" | "unclear" | "missing" | "could_not_check" | "not_needed";

export interface Proof {
  id: string;
  document_id: string | null;
  page: number | null;
  quote: string | null;
  value: string | null;
  /** Only for a count from before or after treatment. */
  number: number | null;
  when: "before" | "after" | null;
}

export interface Item {
  id: string;
  section: string;
  title: string;
  wording: string;
  policy_quote: string | null;
  policy_label: string;
  source_url: string;
  status: ItemStatus;
  looked_in: string[];
  /** The nearest page when nothing answers the item. */
  closest: { document_id: string; page: number } | null;
  /** A page that came after the question suggests an answer. */
  answered: boolean;
  settle_note: string | null;
  settled_by: string | null;
  settled_at: string | null;
  proofs: Proof[];
  /** The question that waits for the doctor, if there is one. */
  question: string | null;
  asked_on: string | null;
  waited: number | null;
}

export interface Doc {
  id: string;
  title: string;
  written_on: string | null;
  author: string | null;
  signed: "yes" | "no" | "unknown";
  usable: "checking" | "yes" | "wrong_patient" | "entered_in_error" | "unreadable";
  source: "ehr" | "upload";
  pages: number;
  /** Pages that do not name this patient. */
  covered: number[];
  /** Pages read from a picture, whose words a person has to compare with it. */
  scanned: number[];
}

export type Method = "portal" | "fax" | "mail" | "esmd";
export type Outcome = "approved" | "partly_approved" | "not_approved" | "rejected";

export interface Package {
  id: string;
  number: number;
  pages: number;
  /** What each page is, in order. */
  outline: string[];
  built_at: string;
  built_by: string;
  /** False when the checklist changed after it was built. */
  current: boolean;
}

export interface Decision {
  outcome: Outcome;
  tracking_number: string | null;
  decided_on: string;
  last_valid_day: string | null;
  reasons: string | null;
  recorded_by: string;
}

export interface Running {
  /** Empty for work that belongs to no patient. */
  request_id: string | null;
  step: "read" | "check" | "search" | "orders" | "suggest";
  state: "waiting" | "running" | "again";
  ahead: number;
  done: number;
  total: number;
}

export interface Background {
  running: Running[];
  ended: { request_id: string; failed: boolean; ended_at: string }[];
  usual_seconds: number | null;
}

export interface OpenRequest {
  request: WorkItem;
  can_edit: boolean;
  /** The record is being read, a file is being checked or the search is running. */
  working: boolean;
  items: Item[];
  documents: Doc[];
  package: Package | null;
  submission: {
    method: Method;
    expedited: boolean;
    sent_on: string;
    recorded_by: string;
  } | null;
  decision: Decision | null;
  /** The decision on the submission before this one. */
  previous: (Decision & { id: string }) | null;
  next_id: string | null;
}
