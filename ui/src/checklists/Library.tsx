import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";

import { api, messageOf } from "../shared/api";
import { Notice } from "../shared/Notice";
import type { LibraryItem } from "../shared/types";
import { useSubmit } from "../shared/useSubmit";

export function Library({ canWrite }: { canWrite: boolean }) {
  const { data, error } = useQuery({
    queryKey: ["checklists", "library"],
    queryFn: () => api<LibraryItem[]>("GET", "/checklist-library"),
  });

  if (error) return <Notice tone="bad">{messageOf(error)}</Notice>;
  if (!data?.length) return null;
  return (
    <section className="library stack">
      <div>
        <h2>Ready-made checklists</h2>
        <p className="soft">
          Start from one of these. It opens as a draft, and your clinic still approves it.
        </p>
      </div>
      {data.map((item) => (
        <LibraryCard key={item.id} item={item} canWrite={canWrite} />
      ))}
    </section>
  );
}

function LibraryCard({ item, canWrite }: { item: LibraryItem; canWrite: boolean }) {
  const cache = useQueryClient();
  const navigate = useNavigate();
  const { busy, problem, submit } = useSubmit(async () => {
    const made = await api<{ id: string }>("POST", `/checklist-library/${item.id}`);
    await cache.invalidateQueries({ queryKey: ["checklists"] });
    void navigate(`/checklists/${made.id}`);
  });
  const available = !item.checklist_id || item.newer;

  return (
    <form className="table-wrap library-item" onSubmit={(event) => void submit(event)}>
      {problem && <Notice tone="bad">{problem}</Notice>}
      <div className="page-head">
        <div>
          <h3>{item.name}</h3>
          <p className="soft">
            {item.payer}, {item.covers}. Policy {item.policy_code}, {item.rules} rules, edition{" "}
            {item.edition}.
          </p>
        </div>
        {canWrite && available && (
          <button className="btn" disabled={busy}>
            {item.newer ? "Start a draft with the update" : "Use this checklist"}
          </button>
        )}
        {!available && <span className="soft">Your clinic has this one</span>}
      </div>
    </form>
  );
}
