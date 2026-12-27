"use client";

import { AlertTriangle, ChevronLeft, ChevronRight, Check, Copy, Info, Search } from "lucide-react";
import Link from "next/link";
import { Tooltip as RadixTooltip } from "radix-ui";
import { type ComponentProps, type ReactNode, useEffect, useState } from "react";

import { useDebounced } from "@/lib/hooks";
import { cn, formatDateTime, formatRelative } from "@/lib/utils";

import { Button } from "./button";
import { Input } from "./form";

type Tone = "neutral" | "pass" | "fail" | "warn" | "info";

const TONES: Record<Tone, string> = {
  neutral: "bg-hover text-ink-2",
  pass: "bg-pass-soft text-pass",
  fail: "bg-fail-soft text-fail",
  warn: "bg-warn-soft text-warn",
  info: "bg-accent-soft text-accent",
};

export function Badge({ tone = "neutral", className, ...props }: ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap [&_svg]:size-3",
        TONES[tone],
        className,
      )}
      {...props}
    />
  );
}

export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <RadixTooltip.Root>
      <RadixTooltip.Trigger asChild>{children}</RadixTooltip.Trigger>
      <RadixTooltip.Portal>
        <RadixTooltip.Content
          sideOffset={5}
          className="z-50 max-w-72 rounded-md bg-ink px-2.5 py-1.5 text-xs leading-relaxed text-canvas"
        >
          {content}
        </RadixTooltip.Content>
      </RadixTooltip.Portal>
    </RadixTooltip.Root>
  );
}

export function InfoTip({ children, label = "More information" }: { children: ReactNode; label?: string }) {
  return (
    <Tooltip content={children}>
      <button type="button" aria-label={label} className="align-middle text-ink-3 hover:text-ink">
        <Info className="size-3.5" />
      </button>
    </Tooltip>
  );
}

/** A titled region. Bordered only when it holds a table or form that needs an edge. */
export function Section({
  title,
  description,
  actions,
  children,
  className,
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("min-w-0 space-y-3", className)}>
      {(title || actions) && (
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            {title && <h2 className="text-base font-semibold">{title}</h2>}
            {description && <p className="mt-0.5 max-w-2xl text-[13px] text-ink-2">{description}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Panel({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("rounded-lg border border-line bg-raised", className)} {...props} />;
}

export function Table({ className, ...props }: ComponentProps<"table">) {
  return (
    <div className="overflow-x-auto rounded-lg border border-line bg-raised">
      <table
        className={cn(
          "w-full text-left text-[13px] [&_td]:border-t [&_td]:border-line [&_td]:px-3 [&_td]:py-2.5 [&_td]:align-middle [&_th]:bg-panel [&_th]:px-3 [&_th]:py-2 [&_th]:text-xs [&_th]:font-medium [&_th]:whitespace-nowrap [&_th]:text-ink-2",
          className,
        )}
        {...props}
      />
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-md bg-hover", className)} />;
}

export function LoadingRows({ rows = 6 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Loading" className="space-y-2">
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className="h-10" />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-lg border border-dashed border-line-strong px-6 py-12 text-center">
      <h3 className="font-semibold">{title}</h3>
      {children && <div className="mx-auto mt-1 max-w-md text-ink-2">{children}</div>}
      {action && <div className="mt-4 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: Error; retry?: () => unknown }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg bg-fail-soft px-4 py-3">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-fail" />
      <div className="flex-1">{error.message}</div>
      {retry && (
        <Button size="sm" onClick={() => retry()}>
          Try again
        </Button>
      )}
    </div>
  );
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn"; children: ReactNode }) {
  return (
    <div
      className={cn(
        "rounded-md px-3.5 py-2.5 text-[13px]",
        tone === "warn" ? "bg-warn-soft" : "bg-accent-soft",
      )}
    >
      {children}
    </div>
  );
}

export function Pagination({
  total,
  limit,
  page,
  onPage,
}: {
  total: number;
  limit: number;
  page: number;
  onPage: (page: number) => void;
}) {
  const pages = Math.ceil(total / limit);
  if (pages <= 1) return null;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between text-[13px] text-ink-2">
      <span>
        {(page - 1) * limit + 1} to {Math.min(page * limit, total)} of {total.toLocaleString("en-US")}
      </span>
      <span className="flex gap-1.5">
        <Button size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft /> Previous
        </Button>
        <Button size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next <ChevronRight />
        </Button>
      </span>
    </nav>
  );
}

export function SearchInput({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
}) {
  const [text, setText] = useState(value);
  const debounced = useDebounced(text);
  useEffect(() => {
    if (debounced !== value) onChange(debounced);
    // Only typing triggers a search; a change of `value` from outside does not.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);
  return (
    <div className="relative w-full sm:w-64">
      <Search aria-hidden className="absolute top-2.5 left-2.5 size-4 text-ink-3" />
      <Input
        type="search"
        aria-label={placeholder}
        placeholder={placeholder}
        value={text}
        onChange={(event) => setText(event.target.value)}
        className="pl-8"
      />
    </div>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      size="sm"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      }}
    >
      {copied ? <Check /> : <Copy />}
      {copied ? "Copied" : label}
    </Button>
  );
}

export function CodeBlock({ code, title, className }: { code: string; title?: string; className?: string }) {
  return (
    <figure className={cn("overflow-hidden rounded-lg border border-line bg-panel", className)}>
      <figcaption className="flex items-center justify-between border-b border-line py-1.5 pr-1.5 pl-3.5 text-[13px] text-ink-2">
        {title}
        <CopyButton text={code} />
      </figcaption>
      <pre tabIndex={0} className="overflow-x-auto p-3.5 font-mono text-[12.5px] leading-relaxed">
        {code}
      </pre>
    </figure>
  );
}

/** Text from a model or a user: shown as is, never as markup. */
export function Payload({ children, className }: { children: string; className?: string }) {
  return (
    <pre
      tabIndex={0}
      className={cn(
        "max-h-96 overflow-auto rounded-md bg-panel p-3 font-mono text-[12.5px] leading-relaxed break-words whitespace-pre-wrap",
        className,
      )}
    >
      {children}
    </pre>
  );
}

export function Time({ iso }: { iso: string | null | undefined }) {
  if (!iso) return <span className="text-ink-3">never</span>;
  return (
    <time dateTime={iso} title={formatDateTime(iso)} suppressHydrationWarning className="whitespace-nowrap">
      {formatRelative(iso)}
    </time>
  );
}

export function TextLink({ className, ...props }: ComponentProps<typeof Link>) {
  return <Link className={cn("text-accent hover:underline", className)} {...props} />;
}

/** The link that names a table row. */
export function RowLink({ className, ...props }: ComponentProps<typeof Link>) {
  return <Link className={cn("font-medium text-ink hover:underline", className)} {...props} />;
}

export function DefinitionList({ items }: { items: [ReactNode, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-[13px]">
      {items.map(([term, value], index) => (
        <div key={index} className="contents">
          <dt className="text-ink-2">{term}</dt>
          <dd className="min-w-0 break-words">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
