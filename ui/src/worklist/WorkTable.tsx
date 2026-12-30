import { CircleAlert } from "lucide-react";
import { Link } from "react-router";

import { StepLine } from "../background/StepLine";
import { daysBetween, fromToday, showDay } from "../shared/dates";
import { hasRole, usePerson } from "../shared/session";
import { Status } from "../shared/Status";
import type { WorkItem } from "../shared/types";
import { badgeOf, nextStep, sendBy } from "./nextStep";
import { OwnerPicker } from "./OwnerPicker";

const HURRY = 3;

export function WorkTable({ rows }: { rows: WorkItem[] }) {
  if (rows.length === 0)
    return (
      <div className="table-wrap empty">
        <h2>No requests in this view</h2>
        <p className="soft">Try another view, or untick "Mine and unassigned".</p>
      </div>
    );
  return (
    // A wide table must be reachable by keyboard to scroll sideways.
    <div className="table-wrap worklist" tabIndex={0} role="region" aria-label="Requests">
      <table>
        <thead>
          <tr>
            {[
              "Patient",
              "Treatment",
              "Treatment date",
              "Send by",
              "Status",
              "Next step",
              "Assigned to",
            ].map((name) => (
              <th key={name} scope="col">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <Row key={row.id} row={row} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Row({ row }: { row: WorkItem }) {
  const person = usePerson();
  const [text, tone, icon] = badgeOf(row);
  const [step, why] = nextStep(row, person.today);
  return (
    <tr>
      <td className="when">
        <Link to={`/requests/${row.id}`}>{row.name}</Link>
        <div className="soft small num">{showDay(row.born)}</div>
        <div className="soft small num">MRN {row.mrn}</div>
      </td>
      <td>
        {row.treatment_name ?? "No checklist yet"}
        <div className="soft small">
          {row.round === "repeat" ? "Repeat treatment" : "First treatment"}
          {row.is_retry && ", resubmission"}
        </div>
      </td>
      <td className="when num">
        {row.planned_on ? showDay(row.planned_on) : "Not planned yet"}
        {row.planned_on && (
          <div className="soft small">{fromToday(person.today, row.planned_on)}</div>
        )}
      </td>
      <td className="when num">
        <SendBy row={row} today={person.today} />
      </td>
      <td>
        <Status text={text} tone={tone} icon={icon} />
        <StepLine id={row.id} />
      </td>
      <td className="next">
        {step}
        <div className="soft small">{why}</div>
      </td>
      <td>
        {hasRole(person, "manager") ? (
          <OwnerPicker row={row} />
        ) : (
          <span className="when">{row.owner ?? "Unassigned"}</span>
        )}
      </td>
    </tr>
  );
}

function SendBy({ row, today }: { row: WorkItem; today: string }) {
  const day = sendBy(row);
  if (!day)
    return row.sent_on ? (
      <>
        {showDay(row.sent_on)}
        <div className="soft small">sent</div>
      </>
    ) : null;
  return (
    <>
      {daysBetween(today, day) <= HURRY ? (
        <span className="flag bad">
          <CircleAlert className="icon" aria-hidden />
          {showDay(day)}
        </span>
      ) : (
        showDay(day)
      )}
      <div className="soft small">{fromToday(today, day)}</div>
    </>
  );
}
