"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { type ReactNode, useState } from "react";

import { cn, formatDay } from "@/lib/utils";

import { Button } from "./ui/button";
import { Table } from "./ui/display";

export interface Series {
  key: string;
  name: string;
  color: string;
}

export const COLORS = {
  blue: "var(--chart-1)",
  orange: "var(--chart-2)",
  pass: "var(--pass-mark)",
  fail: "var(--fail-mark)",
  error: "var(--warn-mark)",
};

type Row = { date: string } & Record<string, string | number | null>;

interface Props {
  title: string;
  description?: ReactNode;
  data: Row[];
  series: Series[];
  format: (value: number | null) => string;
  kind?: "line" | "bar";
  domain?: [number, number];
  /** What to say when no day has a value. */
  empty: string;
  height?: number;
}

function Key({ item, kind }: { item: Series; kind: "line" | "bar" }) {
  return (
    <span
      aria-hidden
      className={cn("inline-block rounded-[1px]", kind === "line" ? "h-0.5 w-3" : "size-2.5")}
      style={{ background: item.color }}
    />
  );
}

/** One measure over time, on one axis, with a hover readout and the same numbers as a table. */
export function TimeChart({
  title,
  description,
  data,
  series,
  format,
  kind = "line",
  domain,
  empty,
  height = 200,
}: Props) {
  const [asTable, setAsTable] = useState(false);
  const measured = data.filter((row) =>
    series.some(({ key }) => row[key] != null && (kind === "line" || row[key] !== 0)),
  );

  const tooltip = ({
    active,
    payload,
    label,
  }: {
    active?: boolean;
    payload?: readonly unknown[];
    label?: unknown;
  }) => {
    const row = (payload as { payload: Row }[] | undefined)?.[0]?.payload;
    if (!active || !row) return null;
    return (
      <div className="rounded-md border border-line-strong bg-raised px-3 py-2 text-xs shadow-lg">
        <div className="mb-1 text-ink-2">{formatDay(String(label))}</div>
        {series.map((item) => (
          <div key={item.key} className="flex items-center gap-2">
            <Key item={item} kind={kind} />
            <span className="font-semibold">{format((row[item.key] as number | null) ?? null)}</span>
            <span className="text-ink-2">{item.name}</span>
          </div>
        ))}
      </div>
    );
  };
  const axes = (
    <>
      <CartesianGrid vertical={false} stroke="var(--line)" />
      <XAxis
        dataKey="date"
        tickFormatter={formatDay}
        tick={{ fill: "var(--ink-3)", fontSize: 11 }}
        axisLine={{ stroke: "var(--line-strong)" }}
        tickLine={false}
        minTickGap={40}
      />
      <YAxis
        tickFormatter={(value: number) => format(value)}
        tick={{ fill: "var(--ink-3)", fontSize: 11 }}
        axisLine={false}
        tickLine={false}
        width={52}
        domain={domain ?? [0, "auto"]}
        tickCount={5}
      />
    </>
  );

  return (
    <figure className="min-w-0 rounded-lg border border-line bg-raised p-4">
      <figcaption className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">{title}</h3>
          {description && <p className="text-[13px] text-ink-2">{description}</p>}
        </div>
        {measured.length > 0 && (
          <Button size="sm" variant="ghost" onClick={() => setAsTable(!asTable)}>
            {asTable ? "Show chart" : "Show table"}
          </Button>
        )}
      </figcaption>
      {measured.length === 0 ? (
        <p className="flex items-center justify-center text-ink-3" style={{ height }}>
          {empty}
        </p>
      ) : asTable ? (
        <div className="max-h-64 overflow-y-auto">
          <Table>
            <thead>
              <tr>
                <th scope="col">Day</th>
                {series.map((item) => (
                  <th scope="col" key={item.key}>
                    {item.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {measured.map((row) => (
                <tr key={row.date}>
                  <td>{formatDay(row.date)}</td>
                  {series.map((item) => (
                    <td key={item.key}>{format((row[item.key] as number | null) ?? null)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      ) : (
        <>
          <ResponsiveContainer width="100%" height={height} initialDimension={{ width: 480, height }}>
            {kind === "line" ? (
              <LineChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }} accessibilityLayer>
                {axes}
                <Tooltip
                  content={tooltip}
                  cursor={{ stroke: "var(--line-strong)" }}
                  isAnimationActive={false}
                />
                {series.map((item) => (
                  <Line
                    key={item.key}
                    dataKey={item.key}
                    name={item.name}
                    stroke={item.color}
                    strokeWidth={2}
                    strokeLinecap="round"
                    // Days without runs are joined over, and every measured day keeps its own point.
                    connectNulls
                    dot={{ r: measured.length > 20 ? 2 : 3, fill: item.color, strokeWidth: 0 }}
                    activeDot={{ r: 5, stroke: "var(--raised)", strokeWidth: 2 }}
                    isAnimationActive={false}
                  />
                ))}
              </LineChart>
            ) : (
              <BarChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }} accessibilityLayer>
                {axes}
                <Tooltip content={tooltip} cursor={{ fill: "var(--hover)" }} isAnimationActive={false} />
                {series.map((item, index) => (
                  <Bar
                    key={item.key}
                    dataKey={item.key}
                    name={item.name}
                    stackId="all"
                    fill={item.color}
                    stroke="var(--raised)"
                    strokeWidth={series.length > 1 ? 1 : 0}
                    maxBarSize={22}
                    radius={index === series.length - 1 ? [3, 3, 0, 0] : 0}
                    isAnimationActive={false}
                  />
                ))}
              </BarChart>
            )}
          </ResponsiveContainer>
          {series.length > 1 && (
            <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
              {series.map((item) => (
                <li key={item.key} className="flex items-center gap-1.5">
                  <Key item={item} kind={kind} />
                  {item.name}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </figure>
  );
}

export function StatTile({
  label,
  value,
  note,
  tone,
}: {
  label: ReactNode;
  value: string;
  note?: ReactNode;
  tone?: "fail";
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[13px] text-ink-2">{label}</dt>
      <dd className="mt-0.5">
        <span className={cn("text-[22px] leading-tight font-semibold", tone === "fail" && "text-fail")}>
          {value}
        </span>
        {note && <span className="mt-0.5 block text-xs text-ink-3">{note}</span>}
      </dd>
    </div>
  );
}

/** A row of headline numbers divided by lines, not by cards. */
export function StatRow({ children }: { children: ReactNode }) {
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-5 border-y border-line py-4 sm:grid-cols-3 lg:flex lg:justify-between lg:[&>div+div]:border-l lg:[&>div+div]:border-line lg:[&>div+div]:pl-6">
      {children}
    </dl>
  );
}

/** A score from 0 to 1 against its threshold. */
export function ScoreMeter({ score, threshold }: { score: number | null; threshold?: number | null }) {
  if (score === null) return <span className="text-ink-3">–</span>;
  const failed = threshold != null && score < threshold - 1e-9;
  return (
    <span className="flex items-center gap-2.5">
      <span aria-hidden className="relative h-1.5 w-24 rounded-full bg-line">
        <span
          className={cn("absolute inset-y-0 left-0 rounded-full", failed ? "bg-fail-mark" : "bg-ink-2")}
          style={{ width: `${score * 100}%` }}
        />
        {threshold != null && (
          <span
            className="absolute -inset-y-1 w-0.5 bg-ink"
            style={{ left: `calc(${threshold * 100}% - 1px)` }}
          />
        )}
      </span>
      {score.toFixed(2)}
    </span>
  );
}
