import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, messageOf } from "../shared/api";
import { useToast } from "../shared/Toast";
import type { Colleague, WorkItem } from "../shared/types";

export function OwnerPicker({ row }: { row: WorkItem }) {
  const cache = useQueryClient();
  const { say } = useToast();
  const people = useQuery({
    queryKey: ["people"],
    queryFn: () => api<Colleague[]>("GET", "/people"),
    staleTime: 60_000,
  });
  const assign = useMutation({
    mutationFn: (person: Colleague) =>
      api("PATCH", `/requests/${row.id}/assignee`, { user_id: person.id, version: row.version }),
    onSuccess: (_, person) => say(`${row.name} is now assigned to ${person.name}.`),
    onError: (error) => say(messageOf(error)),
    onSettled: async () => {
      // A list still loading from before the change would show the old owner.
      await cache.cancelQueries({ queryKey: ["work"] });
      await cache.invalidateQueries({ queryKey: ["work"] });
    },
  });
  const specialists = people.data?.filter((p) => p.roles.includes("specialist")) ?? [];
  const known = specialists.some((p) => p.id === row.assigned_to);

  return (
    <select
      name={`owner-${row.id}`}
      aria-label={`Assigned to, for ${row.name}`}
      value={row.assigned_to ?? ""}
      disabled={assign.isPending}
      onChange={(event) => {
        const person = specialists.find((p) => p.id === event.target.value);
        if (person) assign.mutate(person);
      }}
    >
      {!known && <option value={row.assigned_to ?? ""}>{row.owner ?? "Choose"}</option>}
      {specialists.map((person) => (
        <option key={person.id} value={person.id}>
          {person.name}
        </option>
      ))}
    </select>
  );
}
