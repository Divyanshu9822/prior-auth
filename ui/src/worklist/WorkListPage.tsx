import { keepPreviousData, useInfiniteQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";

import { api, messageOf } from "../shared/api";
import { Notice } from "../shared/Notice";
import { hasRole, usePerson } from "../shared/session";
import type { View, WorkPage } from "../shared/types";
import { useSearch } from "./search";
import { StartRequest } from "./StartRequest";
import { WorkTable } from "./WorkTable";

const VIEWS: [View, string][] = [
  ["todo", "To do"],
  ["waiting", "Waiting"],
  ["approved", "Approved"],
  ["all", "All"],
];

export function WorkListPage() {
  const person = usePerson();
  const { text, setText } = useSearch();
  const [starting, setStarting] = useState(false);
  const canOwn = hasRole(person, "specialist");
  const [params, setParams] = useSearchParams();
  const view = VIEWS.find(([id]) => id === params.get("view"))?.[0] ?? "todo";
  const [mine, setMine] = useState(canOwn && !params.has("view"));

  // A search looks through everyone's requests, whatever tab is open.
  const wanted = text ? { view: "all", mine: false, text } : { view, mine };
  const list = useInfiniteQuery({
    queryKey: ["work", wanted],
    queryFn: ({ pageParam }) =>
      api<WorkPage>("POST", "/requests/search", { ...wanted, after: pageParam }),
    initialPageParam: null as WorkPage["next"],
    getNextPageParam: (page) => page.next,
    placeholderData: keepPreviousData,
  });

  const counts = list.data?.pages[0]?.counts;
  const total = counts && counts.todo + counts.waiting + counts.approved;
  const rows = list.data?.pages.flatMap((page) => page.requests) ?? [];

  return (
    <div className="page-body">
      <div className="page-head">
        <h1>{text ? "Search results" : "Work list"}</h1>
        {canOwn && (
          <button className="btn main" onClick={() => setStarting(true)}>
            <Plus className="icon" aria-hidden />
            New request
          </button>
        )}
        {starting && <StartRequest onClose={() => setStarting(false)} />}
      </div>
      {text ? (
        <div className="filters">
          <span>
            {total ?? 0} {total === 1 ? "request" : "requests"} for <strong>{text}</strong>
          </span>
          <button className="btn plain" onClick={() => setText("")}>
            Clear search
          </button>
        </div>
      ) : (
        <>
          <div className="views" role="group" aria-label="Views">
            {VIEWS.map(([id, name]) => (
              <button
                key={id}
                aria-pressed={view === id}
                onClick={() => setParams({ view: id }, { replace: true })}
              >
                {name} <span className="num">{id === "all" ? total : counts?.[id]}</span>
              </button>
            ))}
          </div>
          <div className="filters">
            {canOwn && (
              <label className="tick">
                <input
                  type="checkbox"
                  name="mine"
                  checked={mine}
                  onChange={(event) => setMine(event.target.checked)}
                />
                Mine and unassigned
              </label>
            )}
            <span className="soft small">
              Most urgent first. "Send by" leaves the payer time to decide before the treatment.
            </span>
          </div>
        </>
      )}
      {list.isError && <Notice tone="bad">{messageOf(list.error)}</Notice>}
      {list.isSuccess && <WorkTable rows={rows} />}
      {list.hasNextPage && (
        <button
          className="btn more"
          disabled={list.isFetchingNextPage}
          onClick={() => void list.fetchNextPage()}
        >
          Show more
        </button>
      )}
    </div>
  );
}
