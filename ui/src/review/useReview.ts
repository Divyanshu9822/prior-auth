import { useQuery, useQueryClient } from "@tanstack/react-query";

import { BACKGROUND } from "../background/useBackground";
import { api, ApiError } from "../shared/api";
import type { OpenRequest } from "../shared/types";

export type Send = (path: string, body?: object) => Promise<OpenRequest>;

/** Every change answers with the whole request, so the screen never needs a second call. */
export function useReview(id: string) {
  const cache = useQueryClient();
  const key = ["request", id];
  const query = useQuery({
    queryKey: key,
    queryFn: () => api<OpenRequest>("GET", `/requests/${id}`),
  });

  // Reading and searching happen in the background. The request is read again once, when that is done.
  const working = query.data?.working ?? false;
  useQuery({
    queryKey: ["progress", id],
    enabled: working,
    refetchInterval: 1500,
    // A result from the round before would end this one too early.
    gcTime: 0,
    queryFn: async () => {
      const now = await api<{ working: boolean }>(
        "GET",
        `/requests/${id}/progress`,
        undefined,
        true,
      );
      if (!now.working) {
        await cache.invalidateQueries({ queryKey: key });
        void cache.invalidateQueries({ queryKey: ["work"] });
        void cache.invalidateQueries({ queryKey: ["history", id] });
      }
      return now;
    },
  });

  const send: Send = async (path, body = {}) => {
    const version = query.data?.request.version;
    try {
      const answer = await api<OpenRequest>("POST", `/requests/${id}${path}`, { version, ...body });
      cache.setQueryData(key, answer);
      void cache.invalidateQueries({ queryKey: BACKGROUND });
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
