import type { RunDetail } from "./api/types";
import { useApi } from "./hooks";

export const isActive = (status: string) => status === "queued" || status === "running";

/** A run that refreshes every second until it has finished. */
export function useRun(id: string) {
  return useApi<RunDetail>(
    `/runs/${id}`,
    {},
    {
      refetchInterval: (query) => (query.state.data && isActive(query.state.data.status) ? 1000 : false),
    },
  );
}
