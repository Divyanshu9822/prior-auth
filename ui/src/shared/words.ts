import type { Area, Entry, Method, Role } from "./types";

export const ROLES: Record<Role, string> = {
  specialist: "Authorization Specialist",
  manager: "Authorization Manager",
  administrator: "System Administrator",
};

export const ROLE_ORDER: Role[] = ["specialist", "manager", "administrator"];

export const AREAS: Record<Area, string> = {
  request: "Request work",
  access: "Viewing and copies",
  checklist: "Checklists",
  account: "Accounts",
};

export const METHODS: Record<Method, string> = {
  portal: "the payer's portal",
  fax: "fax",
  mail: "mail",
  esmd: "electronic submission (esMD)",
};

export const CLOSED: Record<string, string> = {
  treated: "the treatment is done",
  canceled: "the treatment was canceled",
  not_needed: "approval is not needed",
  started_by_mistake: "it was started by mistake",
  approval_ended: "its approval ended",
};

const roleName = (role: string | undefined) => ROLES[role as Role] ?? "a";
const to = (name: string | null) => (name ? `: ${name}` : "");

type Words = (detail: string | undefined, target: string | null) => string;

const ACTIONS: Record<string, Words> = {
  sign_in: () => "Signed in",
  sign_out: (why) =>
    why === "idle"
      ? "Signed out after 15 minutes without activity"
      : why === "lock"
        ? "Locked the screen"
        : "Signed out",
  password_link_asked: (_, who) => `Asked for a password link${to(who)}`,
  password_link_sent: (_, who) => `Sent a password link${to(who)}`,
  password_set: () => "Chose a new password",
  confirm_password: () => "Confirmed their password",
  clinic_set_up: (_, who) => `Set up the clinic${to(who)}`,
  clinic_settings_changed: () => "Changed the clinic settings",
  old_sign_ins_removed: () => "Removed old sign-ins and links",
  patient_removal_started: () => "Began deleting an old patient record",
  patient_removed: () => "Deleted an old patient record",
  person_added: (_, who) => `Added a person${to(who)}`,
  role_given: (role, who) => `Gave the ${roleName(role)} role${to(who)}`,
  role_removed: (role, who) => `Removed the ${roleName(role)} role${to(who)}`,
  account_on: (_, who) => `Turned on the account${to(who)}`,
  account_off: (_, who) => `Turned off the account${to(who)}`,
  refused_by_role: () => "Tried something their role does not allow",
  activity_viewed: () => "Viewed the activity log",
  activity_exported: () => "Exported the activity log",
  work_list_viewed: () => "Viewed the work list",
  patients_searched: () => "Searched for a patient",
  record_read: () => "Read the record from the EHR",
  checklist_filled: () => "Searched the record and filled the checklist",
  question_copied: (_, item) => `Copied a question for the doctor${to(item)}`,
  request_opened: () => "Opened the request",
  request_started: () => "Started the request by hand",
  file_upload_started: () => "Began adding a file",
  file_added: () => "Added a file",
  read_document_started: () => "Began checking an added file",
  read_document_failed: () => "Could not check a file, will try again",
  file_checked: (verdict) =>
    ({
      yes: "Checked a file: it names this patient",
      wrong_patient: "Checked a file: it does not name this patient",
    })[verdict ?? ""] ?? "Checked a file: it could not be read",
  history_opened: () => "Opened the history of the request",
  picture_opened: () => "Opened a picture of a page",
  other_picture_opened: () => "Opened a picture of a page that may belong to another patient",
  page_opened: () => "Opened a page of the record",
  other_page_opened: () => "Opened a page that may belong to another patient",
  item_confirmed: (_, item) => `Confirmed${to(item)}`,
  item_reopened: (_, item) => `Reopened${to(item)}`,
  item_not_needed: (_, item) => `Marked as not needed${to(item)}`,
  finding_rejected: (_, item) => `Removed a wrong finding${to(item)}`,
  proof_added: (_, item) => `Added proof from a page${to(item)}`,
  question_closed: (how, item) =>
    `${how === "cannot_confirm" ? "Recorded that the doctor cannot confirm" : "Took back a question"}${to(item)}`,
  assigned: (_, who) => `Assigned the request${to(who)}`,
  overview_viewed: () => "Opened the overview",
  checklist_added: (_, name) => `Added a treatment${to(name)}`,
  library_used: (_, name) => `Started from a ready-made checklist${to(name)}`,
  library_update_started: (_, name) => `Started a draft from a library update${to(name)}`,
  draft_started: (_, name) => `Started a new draft${to(name)}`,
  draft_changed: (_, name) => `Changed the time limits in a draft${to(name)}`,
  rule_added: (_, name) => `Added a rule to a draft${to(name)}`,
  rule_changed: (_, name) => `Changed a rule in a draft${to(name)}`,
  rule_retired: (_, name) => `Retired a rule in a draft${to(name)}`,
  sent_for_review: (_, name) => `Sent a checklist for review${to(name)}`,
  sent_back: (_, name) => `Sent a checklist back${to(name)}`,
  version_approved: (_, name) => `Approved a checklist${to(name)}`,
  package_built: () => "Built the package",
  package_page_opened: () => "Opened a page of the package",
  package_downloaded: () => "Downloaded the package",
  sent: (how) => `Marked as sent by ${METHODS[how as Method] ?? how}`,
  next_try_started: () => "Closed this try and started the next one",
  request_retried: () => "Started a new try after the answer",
  date_changed: () => "Changed the treatment date",
  closed: (why) => `Closed the request: ${CLOSED[why ?? ""] ?? why}`,
  decided: (outcome) => `Recorded the decision: ${outcome?.replaceAll("_", " ")}`,
};

const FAILED: Record<string, string> = {
  other_page_opened: "Was refused a page that may belong to another patient",
  other_picture_opened: "Was refused a picture that may belong to another patient",
  sign_in: "Sign-in failed",
  confirm_password: "Wrong password for a change",
};

export function describe(entry: Entry): string {
  const [name = "", detail] = entry.action.split(":");
  if (entry.result !== "ok" && FAILED[name]) {
    const paused = entry.result === "refused" && entry.area === "account" ? ", account paused" : "";
    return `${FAILED[name]}${paused}${to(entry.target)}`;
  }
  return ACTIONS[name]?.(detail, entry.target) ?? name.replaceAll("_", " ");
}

export function actorOf(entry: Entry): string {
  if (entry.actor) return entry.actor;
  const outside = entry.action === "sign_in" || entry.action === "password_link_asked";
  return outside ? "Not signed in" : "System";
}
