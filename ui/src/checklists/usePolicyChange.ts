import { useQuery } from "@tanstack/react-query";

import { api } from "../shared/api";
import type { PolicyChange, PolicyCheck } from "../shared/types";

export const usePolicyChecks = () =>
  useQuery({
    queryKey: ["checklists", "policy-checks"],
    queryFn: () => api<PolicyCheck[]>("GET", "/policy-checks"),
  });

export const usePolicyChange = (id: string) =>
  useQuery({
    queryKey: ["checklists", id, "policy-change"],
    queryFn: () => api<PolicyChange | null>("GET", `/checklists/${id}/policy-change`),
  });
