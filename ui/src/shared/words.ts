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

type Words = (detail: string | undefined, target: string | null, more?: string) => string;

const amount = (count: string | undefined, what: string) =>
  count === undefined ? "" : `, ${count} ${what}${count === "1" ? "" : "s"}`;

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
  ehr_test_asked: () => "Asked for a test of the EHR connection",
  ehr_key_made: () => "Made a new key for signing in to the EHR",
  ehr_change_asked: () => "Entered new settings for the EHR connection",
  ehr_connected: () => "Tested the new EHR settings. They work and are in use now.",
  ehr_refused: (outcome) =>
    `Tested the new EHR settings. They were not used. ${EHR_REFUSED[outcome ?? ""] ?? ""}`.trim(),
  ehr_disconnected: () => "Disconnected the EHR",
  patients_unlinked: (count) =>
    `The EHR changed, so ${count} ${count === "1" ? "patient is" : "patients are"} matched again by record number, name and birth date`,
  test_ehr_started: () => "Began testing the EHR connection",
  test_ehr_failed: () => "Could not finish the test of the EHR connection, will try again",
  test_ehr_given_up: () => "Could not finish the test of the EHR connection",
  ehr_tested: (outcome) => EHR_TESTED[outcome ?? ""] ?? "Tested the EHR connection",
  old_sign_ins_removed: () => "Removed old sign-ins and links",
  patient_removal_started: () => "Began deleting an old patient record",
  patient_removed: () => "Deleted an old patient record",
  person_added: (_, who) => `Added a person${to(who)}`,
  role_given: (role, who) => `Gave the ${roleName(role)} role${to(who)}`,
  role_removed: (role, who) => `Removed the ${roleName(role)} role${to(who)}`,
  account_on: (_, who) => `Turned on the account${to(who)}`,
  account_off: (_, who) => `Turned off the account${to(who)}`,
  refused_by_role: () => "Tried an action their role does not allow",
  activity_viewed: () => "Viewed the activity log",
  activity_exported: () => "Exported the activity log",
  background_viewed: () => "Viewed background work",
  work_list_viewed: () => "Viewed the work list",
  patients_searched: () => "Searched for a patient",
  record_read: (how, _, count) =>
    `${how === "part" ? "Read part of the record from the EHR" : "Read the record from the EHR"}${amount(count, "new note")}`,
  order_check_due: () => "Planned a check for new orders",
  find_orders_started: () => "Began looking for new orders in the EHR",
  find_orders_failed: () => "Could not look for new orders, will try again",
  find_orders_given_up: () => "Could not look for new orders",
  orders_checked: (how, _, count) =>
    how === "none"
      ? "Could not check for new orders, because the EHR did not answer"
      : `${how === "all" ? "Checked the EHR for new orders" : "Checked part of the EHR for new orders"}${amount(count, "new request")}`,
  request_found: () => "Started a request for an order in the EHR",
  approval_needed: () => "Confirmed that approval is needed",
  new_notes_asked: () => "Asked for a new search of the record",
  fetch_record_started: () => "Began reading the record from the EHR",
  fetch_record_failed: () => "Could not read the record from the EHR, will try again",
  fetch_record_given_up: () => "Could not read the record from the EHR",
  notes_set_aside: (count) =>
    `Set aside ${count === "1" ? "a note" : `${count} notes`} that the EHR corrected or withdrew`,
  proof_withdrawn: () => "Opened items again because the EHR withdrew the note behind them",
  find_proof_started: () => "Began searching the record for proof",
  find_proof_failed: () => "Could not search the record, will try again",
  find_proof_given_up: () =>
    "Could not search the record. The authorization team looks for the proof.",
  proof_searched: () => "Searched the record and filled the checklist",
  proof_left_to_staff: () =>
    "No search is set up here. The authorization team looks for the proof.",
  proof_no_longer_needed: () => "Stopped a search, because the request had moved on",
  answer_undone: (_, item) => `Undid the last change${to(item)}`,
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
  finding_rejected: (_, item) => `Rejected a finding${to(item)}`,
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
  policy_check_planned: () => "Planned today's check of a policy page",
  check_policy_started: () => "Opened a policy page to look for changes",
  check_policy_failed: () => "Could not read a policy page, will try again",
  check_policy_given_up: () => "Could not read a policy page today",
  policy_checked: (outcome) => POLICY_CHECKED[outcome ?? ""] ?? "Checked a policy page",
  suggest_changes_started: () => "Began comparing a policy change with a checklist",
  suggest_changes_failed: () => "Could not suggest checklist changes, will try again",
  suggest_changes_given_up: () =>
    "Could not suggest checklist changes. The authorization team writes them.",
  changes_suggested: () => "Suggested checklist changes for a person to check",
  nothing_suggested: () => "Found no checklist change to suggest",
  suggestion_decided: (state, name) =>
    `${state === "rejected" ? "Rejected" : "Accepted"} a suggested change${
      state === "changed" ? " with other wording" : ""
    }${to(name)}`,
  own_wording_added: (_, name) => `Wrote own wording for a policy change${to(name)}`,
  rules_still_right: (_, name) =>
    `Marked the rules as still right after a policy change${to(name)}`,
  order_codes_changed: (_, name) => `Changed the order codes${to(name)}`,
  version_approved: (_, name) => `Approved a checklist${to(name)}`,
  package_built: () => "Built the package",
  package_page_opened: () => "Opened a page of the package",
  package_downloaded: () => "Downloaded the package",
  sent: (how) => `Marked as sent by ${METHODS[how as Method] ?? how}`,
  next_try_started: () => "Closed this request and started a resubmission",
  request_retried: () => "Started a resubmission after the decision",
  date_changed: () => "Changed the treatment date",
  closed: (why) => `Closed the request: ${CLOSED[why ?? ""] ?? why}`,
  decided: (outcome) => `Recorded the decision: ${outcome?.replaceAll("_", " ")}`,
};

const EHR_TESTED: Record<string, string> = {
  connected: "Tested the EHR connection. The app read from the EHR.",
  answered: "Tested the EHR connection. The EHR answered, with nothing to read yet.",
  simulated: "Tested the simulated EHR",
  no_answer: "Tested the EHR connection. The EHR did not answer.",
  sign_in_failed: "Tested the EHR connection. The EHR refused the sign-in.",
  no_access: "Tested the EHR connection. The EHR did not allow the read.",
  not_fhir: "Tested the EHR connection. The address is not a FHIR R4 server.",
  read_failed: "Tested the EHR connection. The read failed.",
  settings_wrong: "Tested the EHR connection. The settings are not right.",
  not_allowed: "Tested the EHR connection. This server may not connect to that address.",
};

const EHR_REFUSED: Record<string, string> = {
  no_answer: "The EHR did not answer.",
  sign_in_failed: "The EHR refused the sign-in.",
  no_access: "The EHR did not allow the read.",
  not_fhir: "The address is not a FHIR R4 server.",
  read_failed: "The read failed.",
  settings_wrong: "The settings are not right.",
  not_allowed: "This server may not connect to that address.",
};

const POLICY_CHECKED: Record<string, string> = {
  same: "Checked a policy page. Nothing changed.",
  changed: "Checked a policy page and found a change",
  failed: "Could not read a policy page",
  went_back: "A policy page shows an earlier text again. Check it by hand.",
  license: "Did not read a policy page, because it asks a person to accept a license first",
};

const FAILED: Record<string, string> = {
  other_page_opened: "Was refused a page that may belong to another patient",
  other_picture_opened: "Was refused a picture that may belong to another patient",
  sign_in: "Sign-in failed",
  confirm_password: "Wrong password for a change",
};

export function describe(entry: Entry): string {
  const [name = "", detail, more] = entry.action.split(":");
  if (entry.result !== "ok" && FAILED[name]) {
    const paused = entry.result === "refused" && entry.area === "account" ? ", account paused" : "";
    return `${FAILED[name]}${paused}${to(entry.target)}`;
  }
  return ACTIONS[name]?.(detail, entry.target, more) ?? name.replaceAll("_", " ");
}

export function actorOf(entry: Entry): string {
  if (entry.actor) return entry.actor;
  const outside = entry.action === "sign_in" || entry.action === "password_link_asked";
  return outside ? "Not signed in" : "System";
}
