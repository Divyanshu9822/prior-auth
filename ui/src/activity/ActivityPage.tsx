import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";

import { api, messageOf } from "../shared/api";
import { showTime } from "../shared/dates";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import type { Area, Entry } from "../shared/types";
import { actorOf, AREAS, describe } from "../shared/words";

interface Page {
  entries: Entry[];
  next: number | null;
}

export function ActivityPage() {
  const manager = hasRole(usePerson(), "manager");
  const [area, setArea] = useState<Area | "">("");
  const log = useInfiniteQuery({
    queryKey: ["activity", area],
    queryFn: ({ pageParam }) => {
      const query = new URLSearchParams();
      if (area) query.set("area", area);
      if (pageParam) query.set("before", String(pageParam));
      return api<Page>("GET", `/activity?${query}`);
    },
    initialPageParam: null as number | null,
    getNextPageParam: (page) => page.next,
    placeholderData: keepPreviousData,
  });
  const entries = log.data?.pages.flatMap((page) => page.entries) ?? [];

  return (
    <div className="page-body">
      <div className="page-head">
        <div>
          <h1>{manager ? "Activity log" : "Account activity"}</h1>
          <p className="soft">
            {manager
              ? "Everything done in your clinic. Nobody can edit or delete it, and viewing it is recorded too."
              : "Sign-ins and changes to accounts. Patient activity is not shown to administrators."}
          </p>
        </div>
        {manager && (
          <div className="actions">
            <div className="field">
              <label htmlFor="area">Show</label>
              <select
                id="area"
                value={area}
                onChange={(event) => setArea(event.target.value as Area | "")}
              >
                <option value="">Everything</option>
                {Object.entries(AREAS).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <a className="btn" href="/api/activity/export" download>
              <Download className="icon" aria-hidden />
              Export 90 days
            </a>
          </div>
        )}
      </div>
      {log.isError && <Notice tone="bad">{messageOf(log.error)}</Notice>}
      {log.isSuccess && <EntryTable entries={entries} manager={manager} />}
      {log.hasNextPage && (
        <button
          className="btn more"
          disabled={log.isFetchingNextPage}
          onClick={() => void log.fetchNextPage()}
        >
          Show older
        </button>
      )}
    </div>
  );
}

function EntryTable({ entries, manager }: { entries: Entry[]; manager: boolean }) {
  return (
    <div className="table-wrap log" tabIndex={0} role="region" aria-label="Activity">
      <table>
        <thead>
          <tr>
            <th scope="col">When</th>
            <th scope="col">Who</th>
            <th scope="col">What happened</th>
            {manager && <th scope="col">Kind</th>}
            {manager && <th scope="col">Patient</th>}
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
              {manager && <td className="when">{AREAS[entry.area]}</td>}
              {manager && (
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
