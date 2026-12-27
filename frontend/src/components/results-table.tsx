"use client";

import { useEffect, useRef } from "react";

import type { Page as PageOf, ResultRow } from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { PAGE_SIZE } from "@/lib/options";
import { formatCost, formatDuration, formatScore, humanize } from "@/lib/utils";

import { FilterBar, FilterSelect } from "./filters";
import { Loaded } from "./page";
import { StatusBadge } from "./status";
import { EmptyState, Pagination, RowLink, SearchInput, Table } from "./ui/display";

export interface ResultFilters {
  status: string;
  metric: string;
  search: string;
  page: number;
}

export function ResultsTable({
  runId,
  live,
  metrics,
  filters,
  onChange,
}: {
  runId: string;
  live: boolean;
  metrics: { key: string; name: string }[];
  filters: ResultFilters;
  onChange: (change: Partial<Record<"status" | "metric" | "search" | "page", string>>) => void;
}) {
  const results = useApi<PageOf<ResultRow>>(
    `/runs/${runId}/results`,
    {
      status: filters.status,
      failed_metric: filters.metric,
      search: filters.search,
      limit: PAGE_SIZE,
      offset: (filters.page - 1) * PAGE_SIZE,
    },
    { refetchInterval: live ? 1500 : false },
  );
  const { refetch } = results;
  const wasLive = useRef(live);
  useEffect(() => {
    // The last cases can finish after the last poll.
    if (wasLive.current && !live) void refetch();
    wasLive.current = live;
  }, [live, refetch]);
  return (
    <div className="space-y-3">
      <FilterBar>
        <SearchInput
          placeholder="Search cases"
          value={filters.search}
          onChange={(search) => onChange({ search })}
        />
        <FilterSelect
          label="Result"
          all="All results"
          value={filters.status}
          onChange={(status) => onChange({ status })}
          options={[
            { value: "failed", label: "Failed" },
            { value: "error", label: "Errors" },
            { value: "passed", label: "Passed" },
            { value: "skipped", label: "Not scored" },
          ]}
        />
        <FilterSelect
          label="Failed metric"
          all="Any metric"
          value={filters.metric}
          onChange={(metric) => onChange({ metric })}
          options={metrics.map((item) => ({ value: item.key, label: `Failed ${item.name.toLowerCase()}` }))}
        />
      </FilterBar>
      <Loaded query={results}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState
              title={
                filters.status || filters.metric || filters.search
                  ? "No matching cases"
                  : live
                    ? "Results appear here as cases finish"
                    : "No results"
              }
            />
          ) : (
            <>
              <Table>
                <thead>
                  <tr>
                    <th scope="col" className="w-10">
                      No.
                    </th>
                    <th scope="col">Case</th>
                    <th scope="col">Result</th>
                    <th scope="col">Score</th>
                    <th scope="col">Output</th>
                    <th scope="col">Latency</th>
                    <th scope="col">Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((row) => (
                    <tr key={row.id}>
                      <td className="text-ink-3">{row.position}</td>
                      <td className="max-w-72">
                        <RowLink href={`/evaluations/${runId}/cases/${row.id}`} className="block truncate">
                          {row.case_name || row.input}
                        </RowLink>
                        {row.case_name && (
                          <span className="block truncate text-xs text-ink-3">{row.input}</span>
                        )}
                      </td>
                      <td>
                        <StatusBadge status={row.status} />
                        {row.failure_category && (
                          <span className="mt-0.5 block text-xs text-ink-3">
                            {humanize(row.failure_category)}
                          </span>
                        )}
                      </td>
                      <td>{formatScore(row.score)}</td>
                      <td className="max-w-80 truncate text-ink-2">{row.output ?? row.error_type}</td>
                      <td>{formatDuration(row.latency_ms)}</td>
                      <td>{formatCost(row.cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <Pagination
                total={data.total}
                limit={PAGE_SIZE}
                page={filters.page}
                onPage={(page) => onChange({ page: String(page) })}
              />
            </>
          )
        }
      </Loaded>
    </div>
  );
}
