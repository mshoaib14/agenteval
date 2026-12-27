"use client";

import Link from "next/link";
import { useState } from "react";

import type { Page as PageOf, SideBySideRow } from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { formatDuration, formatScore } from "@/lib/utils";

import { Loaded } from "./page";
import { StatusBadge } from "./status";
import { EmptyState, Pagination } from "./ui/display";
import { Switch } from "./ui/form";

const LIMIT = 10;

/** The same case answered by several runs, next to each other. */
export function SideBySide({ runs }: { runs: { id: string; label: string }[] }) {
  const [changedOnly, setChangedOnly] = useState(true);
  const [page, setPage] = useState(1);
  const rows = useApi<PageOf<SideBySideRow>>("/comparisons/side-by-side", {
    run_id: runs.map((run) => run.id),
    changed_only: changedOnly,
    limit: LIMIT,
    offset: (page - 1) * LIMIT,
  });
  return (
    <div className="space-y-3">
      <label className="flex items-center gap-2.5 text-[13px]">
        <Switch
          checked={changedOnly}
          onCheckedChange={(checked) => {
            setChangedOnly(checked);
            setPage(1);
          }}
        />
        Only cases with different results
      </label>
      <Loaded query={rows}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="Every case had the same result">
              Turn off the filter to read all outputs side by side.
            </EmptyState>
          ) : (
            <>
              <ul className="space-y-4">
                {data.items.map((row) => (
                  <li key={row.case_key} className="overflow-hidden rounded-lg border border-line">
                    <div className="border-b border-line bg-panel px-4 py-2.5">
                      <h3 className="font-medium">{row.name || row.input}</h3>
                      {row.name && <p className="text-[13px] text-ink-2">{row.input}</p>}
                      {row.expected && <p className="text-[13px] text-ink-2">Expected: {row.expected}</p>}
                    </div>
                    <div className="grid divide-y divide-line sm:grid-flow-col sm:auto-cols-fr sm:divide-x sm:divide-y-0 sm:overflow-x-auto">
                      {row.cells.map((cell, index) => {
                        const run = runs[index];
                        return (
                          <div key={index} className="min-w-60 space-y-2 p-4">
                            <p className="flex flex-wrap items-center gap-2 text-[13px]">
                              <span className="font-medium">{run?.label}</span>
                              {cell.status && <StatusBadge status={cell.status} />}
                              <span className="text-ink-2">
                                {formatScore(cell.score)}, {formatDuration(cell.latency_ms)}
                              </span>
                            </p>
                            <p className="line-clamp-8 text-[13px] break-words whitespace-pre-wrap">
                              {cell.result_id
                                ? cell.output || "Empty output"
                                : "This case is not in the run."}
                            </p>
                            {cell.result_id && run && (
                              <Link
                                href={`/evaluations/${run.id}/cases/${cell.result_id}`}
                                className="text-[13px] text-accent hover:underline"
                              >
                                Inspect<span className="sr-only"> {run.label} on this case</span>
                              </Link>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </li>
                ))}
              </ul>
              <Pagination total={data.total} limit={LIMIT} page={page} onPage={setPage} />
            </>
          )
        }
      </Loaded>
    </div>
  );
}
