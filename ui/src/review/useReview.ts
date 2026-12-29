import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ApiError } from "../shared/api";
import type { Doc, OpenRequest } from "../shared/types";

export type Send = (path: string, body?: object) => Promise<OpenRequest>;

/** Every change answers with the whole request, so the screen never needs a second call. */
export function useReview(id: string) {
  const cache = useQueryClient();
  const key = ["request", id];
  const query = useQuery({
    queryKey: key,
    queryFn: () => api<OpenRequest>("GET", `/requests/${id}`),
  });

  // A new file takes a few seconds to check. The request is read again once, when that is done.
  const checking = query.data?.documents.some((doc) => doc.usable === "checking") ?? false;
  useQuery({
    queryKey: ["documents", id],
    enabled: checking,
    refetchInterval: 1500,
    queryFn: async () => {
      const now = await api<Pick<Doc, "id" | "usable">[]>("GET", `/requests/${id}/documents`);
      if (!now.some((doc) => doc.usable === "checking"))
        await cache.invalidateQueries({ queryKey: key });
      return now;
    },
  });

  const send: Send = async (path, body = {}) => {
    const version = query.data?.request.version;
    try {
      const answer = await api<OpenRequest>("POST", `/requests/${id}${path}`, { version, ...body });
      cache.setQueryData(key, answer);
      void cache.invalidateQueries({ queryKey: ["work"] });
      void cache.invalidateQueries({ queryKey: ["history", id] });
      return answer;
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) await query.refetch();
      throw error;
    }
  };

  return { ...query, send };
}
