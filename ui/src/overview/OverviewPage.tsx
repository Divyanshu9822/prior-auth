import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";

import { api, messageOf } from "../shared/api";
import { fromToday, showDay } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { usePerson } from "../shared/session";
import { Status } from "../shared/Status";
import type { Overview, WorkItem } from "../shared/types";
import { badgeOf, nextStep, sendBy } from "../worklist/nextStep";
import { WeekChart } from "./WeekChart";

export function OverviewPage() {
  const { data, error } = useQuery({
    queryKey: ["work", "overview"],
    queryFn: () => api<Overview>("GET", "/overview"),
  });
  if (error) return <Notice tone="bad">{messageOf(error)}</Notice>;
  if (!data) return null;
  const { figures } = data;

  return (
    <div className="page-body stack">
      <h1>Overview</h1>
      <div className="figures">
        <Figure n={figures.todo} text="to work on" view="todo" />
        <Figure n={figures.due_soon} text="must be sent within 7 days" view="todo" />
        <Figure n={figures.waiting} text="waiting for a doctor or payer" view="waiting" />
        <Figure n={figures.ends_too_early} text="planned after approval ends" view="todo" />
      </div>
      <div className="cols">
        <WeekChart weeks={data.weeks} />
        <People people={data.people} />
      </div>
      <NextToSend rows={data.next} />
    </div>
  );
}

function Figure({ n, text, view }: { n: number; text: string; view: string }) {
  return (
    <Link to={`/work?view=${view}`}>
      <strong className="num">{n}</strong>
      {text}
    </Link>
  );
}

function People({ people }: { people: Overview["people"] }) {
  return (
    <section className="stack">
      <h2>Work by person</h2>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Work by person">
        <table>
          <thead>
            <tr>
              <th scope="col">Person</th>
              <th scope="col">To do</th>
              <th scope="col">Waiting</th>
              <th scope="col">Send within 7 days</th>
            </tr>
          </thead>
          <tbody>
            {people.map((person) => (
              <tr key={person.id}>
                <td>{person.name}</td>
                <td className="num">{person.todo}</td>
                <td className="num">{person.waiting}</td>
                <td className="num">{person.due_soon}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function NextToSend({ rows }: { rows: WorkItem[] }) {
  const { today } = usePerson();
  if (rows.length === 0) return null;
  return (
    <section className="stack">
      <h2>Next to send</h2>
      <div className="table-wrap worklist" tabIndex={0} role="region" aria-label="Next to send">
        <table>
          <thead>
            <tr>
              {["Patient", "Send by", "Status", "Next step", "Assigned to"].map((name) => (
                <th key={name} scope="col">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const [text, tone, icon] = badgeOf(row);
              const [step, why] = nextStep(row, today);
              const day = sendBy(row);
              return (
                <tr key={row.id}>
                  <td className="when">
                    <Link to={`/requests/${row.id}`}>{row.name}</Link>
                    <div className="soft small num">{showDay(row.born)}</div>
                    <div className="soft small num">MRN {row.mrn}</div>
                  </td>
                  <td className="when num">
                    {day ? showDay(day) : "Not planned yet"}
                    {day && <div className="soft small">{fromToday(today, day)}</div>}
                  </td>
                  <td>
                    <Status text={text} tone={tone} icon={icon} />
                  </td>
                  <td className="next">
                    {step}
                    <div className="soft small">{why}</div>
                  </td>
                  <td>{row.owner ?? "Unassigned"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
