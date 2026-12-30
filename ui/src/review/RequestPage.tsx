import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useLocation, useParams } from "react-router";

import { api, messageOf } from "../shared/api";
import { daysBetween, showDay } from "../shared/dates";
import { EntryTable } from "../shared/EntryTable";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import { Status } from "../shared/Status";
import type { Entry, WorkItem } from "../shared/types";
import { badgeOf, sendBy } from "../worklist/nextStep";
import { Checklist } from "./Checklist";
import { DecisionTab } from "./DecisionTab";
import { PackageTab } from "./PackageTab";
import { Starting } from "./Starting";
import { useReview } from "./useReview";

export type Tab = "checklist" | "package" | "decision" | "history";
const TABS: [Tab, string][] = [
  ["checklist", "Checklist"],
  ["package", "Package"],
  ["decision", "Decision"],
  ["history", "History"],
];

export function RequestPage() {
  const { id = "" } = useParams();
  return <OneRequest key={id} id={id} />;
}

function OneRequest({ id }: { id: string }) {
  const [tab, setTab] = useState<Tab>(
    useLocation().state === "decision" ? "decision" : "checklist",
  );
  const { data, error, send } = useReview(id);

  if (error && !data)
    return (
      <div className="page-body">
        <Notice tone="bad">{messageOf(error)}</Notice>
      </div>
    );
  if (!data) return null;
  return (
    <div className="request">
      <PatientBar request={data.request} />
      <Tabs request={data.request} tab={tab} onTab={setTab} />
      {tab === "checklist" &&
        (data.request.status === "new" || data.request.status === "searching" ? (
          <Starting data={data} send={send} />
        ) : (
          <Checklist key={id} data={data} send={send} />
        ))}
      {tab === "package" && <PackageTab data={data} send={send} onTab={setTab} />}
      {tab === "decision" && <DecisionTab key={id} data={data} send={send} onTab={setTab} />}
      {tab === "history" && <History id={id} />}
    </div>
  );
}

interface TabsProps {
  request: WorkItem;
  tab: Tab;
  onTab: (tab: Tab) => void;
}

function Tabs({ request, tab, onTab }: TabsProps) {
  const person = usePerson();
  const next: Partial<Record<WorkItem["status"], [Tab, string]>> = {
    ready: ["package", "Build and send"],
    sent: ["decision", "Record the decision"],
    not_approved: ["decision", "See the reason"],
    rejected: ["decision", "See the reason"],
  };
  const step = hasRole(person, "specialist") ? next[request.status] : undefined;
  return (
    <div className="views-bar">
      <div className="views" role="group" aria-label="Request">
        {TABS.map(([name, text]) => (
          <button key={name} aria-pressed={tab === name} onClick={() => onTab(name)}>
            {text}
          </button>
        ))}
      </div>
      {step && step[0] !== tab && (
        <button className="btn main" onClick={() => onTab(step[0])}>
          {step[1]}
        </button>
      )}
    </div>
  );
}

function PatientBar({ request }: { request: WorkItem }) {
  const { today } = usePerson();
  const [text, tone, icon] = badgeOf(request);
  const age = Math.floor(daysBetween(request.born, today) / 365.2425);
  const send = sendBy(request);
  const facts: [string, string][] = [
    ["Born", `${showDay(request.born)} (${age})`],
    ["MRN", request.mrn],
    ["Payer", request.payer ?? "Not known yet"],
    [
      "Treatment",
      `${request.treatment_name ?? "No checklist yet"}, ${request.round === "repeat" ? "repeat" : "first"}`,
    ],
    ["Treatment date", request.planned_on ? showDay(request.planned_on) : "Not planned yet"],
  ];
  if (send) facts.push(["Send by", showDay(send)]);
  if (request.last_valid_day) facts.push(["Approval ends", showDay(request.last_valid_day)]);

  return (
    <div className="patient">
      <Link className="btn square" to="/work" aria-label="Back to the work list">
        <ArrowLeft className="icon" aria-hidden />
      </Link>
      <h1>{request.name}</h1>
      <dl className="num">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <Status text={text} tone={tone} icon={icon} />
    </div>
  );
}

function History({ id }: { id: string }) {
  const { data, error } = useQuery({
    queryKey: ["history", id],
    queryFn: () => api<Entry[]>("GET", `/requests/${id}/history`),
  });
  return (
    <div className="page-body">
      {error && <Notice tone="bad">{messageOf(error)}</Notice>}
      {data && <EntryTable entries={data} withPatient={false} />}
    </div>
  );
}
