"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { Fragment, type ReactNode } from "react";
import type { UseQueryResult } from "@tanstack/react-query";

import { useTitle } from "@/lib/hooks";

import { ErrorState, LoadingRows } from "./ui/display";

interface PageProps {
  title: string;
  /** Shown instead of the plain title, e.g. with badges. */
  heading?: ReactNode;
  description?: ReactNode;
  breadcrumbs?: { label: string; href: string }[];
  actions?: ReactNode;
  children: ReactNode;
}

export function Page({ title, heading, description, breadcrumbs, actions, children }: PageProps) {
  useTitle(title);
  return (
    <div className="space-y-6">
      <header className="space-y-2">
        {breadcrumbs && (
          <nav aria-label="Breadcrumb">
            <ol className="flex flex-wrap items-center gap-1 text-[13px] text-ink-3">
              {breadcrumbs.map((crumb) => (
                <Fragment key={crumb.href}>
                  <li>
                    <Link href={crumb.href} className="hover:text-ink hover:underline">
                      {crumb.label}
                    </Link>
                  </li>
                  <li aria-hidden>
                    <ChevronRight className="size-3.5" />
                  </li>
                </Fragment>
              ))}
              <li aria-current="page" className="max-w-80 truncate text-ink-2">
                {title}
              </li>
            </ol>
          </nav>
        )}
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
          <div className="min-w-0">
            <h1 className="flex flex-wrap items-center gap-2.5 text-[22px] leading-tight font-semibold tracking-tight">
              {heading ?? title}
            </h1>
            {description && <div className="mt-1 max-w-3xl text-ink-2">{description}</div>}
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
      </header>
      {children}
    </div>
  );
}

/** Loading, error and data states of one query. */
export function Loaded<T>({
  query,
  children,
  loading,
}: {
  query: UseQueryResult<T, Error>;
  children: (data: T) => ReactNode;
  loading?: ReactNode;
}) {
  if (query.data !== undefined) return children(query.data);
  if (query.error) return <ErrorState error={query.error} retry={query.refetch} />;
  return loading ?? <LoadingRows />;
}
