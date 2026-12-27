"use client";

import {
  keepPreviousData,
  type QueryKey,
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { api, ApiError, type Params } from "@/lib/api/client";

/** GET with caching. The key holds the path and parameters, and the cache is cleared on workspace switch. */
export function useApi<T>(
  path: string | null,
  params: Params = {},
  options: Partial<UseQueryOptions<T, ApiError>> = {},
) {
  return useQuery<T, ApiError>({
    queryKey: [path, params] as QueryKey,
    queryFn: () => api.get<T>(path as string, params),
    enabled: path !== null,
    placeholderData: keepPreviousData as never,
    ...options,
  });
}

/** A change on the server. Everything cached is refetched, because most records appear on several pages. */
export function useAction<Input = void, Output = unknown>(
  action: (input: Input) => Promise<Output>,
  options: {
    success?: string | ((output: Output) => string);
    onSuccess?: (output: Output) => void;
    quiet?: boolean;
  } = {},
) {
  const client = useQueryClient();
  return useMutation<Output, ApiError, Input>({
    mutationFn: action,
    onSuccess: (output) => {
      void client.invalidateQueries();
      const { success } = options;
      if (success) toast.success(typeof success === "function" ? success(output) : success);
      options.onSuccess?.(output);
    },
    onError: (error) => {
      if (!options.quiet) toast.error(error.message);
    },
  });
}

/** Filters and paging kept in the URL, so a view can be shared and survives going back. */
export function useUrlState<Keys extends string>(defaults: Record<Keys, string>) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const state = Object.fromEntries(
    Object.entries(defaults).map(([key, fallback]) => [key, search.get(key) ?? fallback]),
  ) as Record<Keys, string>;
  const set = useCallback(
    (changes: Partial<Record<Keys | "page", string>>) => {
      const next = new URLSearchParams(search.toString());
      // A new filter starts again from the first page.
      if (!("page" in changes)) next.delete("page");
      for (const [key, value] of Object.entries(changes) as [string, string][]) {
        if (!value || value === (defaults as Record<string, string>)[key]) next.delete(key);
        else next.set(key, value);
      }
      const query = next.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [defaults, pathname, router, search],
  );
  const page = Math.max(1, Number(search.get("page")) || 1);
  return [{ ...state, page }, set] as const;
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

export function useTitle(title: string | undefined) {
  useEffect(() => {
    if (title) document.title = `${title} | AgentEval`;
  }, [title]);
}
