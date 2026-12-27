"use client";

import type { ReactNode } from "react";

import type { Page, ProjectListItem } from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { cn, label as labelOf } from "@/lib/utils";

import { Select } from "./ui/form";

export function FilterBar({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}

export function FilterSelect({
  label,
  value,
  onChange,
  options,
  all,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: readonly string[] | { value: string; label: string }[];
  /** The label of the choice that applies no filter. */
  all?: string;
  className?: string;
}) {
  return (
    <Select
      aria-label={label}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={cn("w-auto max-w-56", className)}
    >
      {all && <option value="">{all}</option>}
      {options.map((option) =>
        typeof option === "string" ? (
          <option key={option} value={option}>
            {labelOf(option)}
          </option>
        ) : (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ),
      )}
    </Select>
  );
}

export function useProjects() {
  return useApi<Page<ProjectListItem>>("/projects", { limit: 200 });
}

export function ProjectFilter({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const projects = useProjects();
  return (
    <FilterSelect
      label="Project"
      all="All projects"
      value={value}
      onChange={onChange}
      options={(projects.data?.items ?? []).map((item) => ({ value: item.id, label: item.name }))}
    />
  );
}

export function DaysFilter({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <FilterSelect
      label="Period"
      value={value}
      onChange={onChange}
      options={[7, 30, 90].map((days) => ({ value: String(days), label: `Last ${days} days` }))}
    />
  );
}
