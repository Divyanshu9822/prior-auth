import { showTime } from "./dates";
import type { Entry } from "./types";
import { actorOf, AREAS, describe } from "./words";

/** History rows. The kind and the patient are left out where the page already says them. */
export function EntryTable({ entries, withPatient }: { entries: Entry[]; withPatient: boolean }) {
  return (
    <div className="table-wrap log" tabIndex={0} role="region" aria-label="Activity">
      <table>
        <thead>
          <tr>
            <th scope="col">When</th>
            <th scope="col">Who</th>
            <th scope="col">What happened</th>
            {withPatient && <th scope="col">Kind</th>}
            {withPatient && <th scope="col">Patient</th>}
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td className="when num">
                <time dateTime={entry.at}>{showTime(entry.at)}</time>
              </td>
              <td className="when">{actorOf(entry)}</td>
              <td>{describe(entry)}</td>
              {withPatient && <td className="when">{AREAS[entry.area]}</td>}
              {withPatient && (
                <td>
                  {entry.patient}
                  {entry.mrn && <div className="soft small num">MRN {entry.mrn}</div>}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
