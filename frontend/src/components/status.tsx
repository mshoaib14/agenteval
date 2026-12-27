import { AlertTriangle, Check, CircleDashed, Loader2, Minus, X } from "lucide-react";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/display";
import { cn, humanize, plural } from "@/lib/utils";

type Tone = "neutral" | "pass" | "fail" | "warn" | "info";

const STATES: Record<string, { tone: Tone; icon: ReactNode; label?: string }> = {
  passed: { tone: "pass", icon: <Check /> },
  completed: { tone: "neutral", icon: <Check /> },
  connected: { tone: "pass", icon: <Check /> },
  healthy: { tone: "pass", icon: <Check /> },
  delivered: { tone: "pass", icon: <Check /> },
  resolved: { tone: "pass", icon: <Check /> },
  failed: { tone: "fail", icon: <X /> },
  error: { tone: "warn", icon: <AlertTriangle /> },
  offline: { tone: "fail", icon: <X /> },
  queue_unreachable: { tone: "fail", icon: <X /> },
  warning: { tone: "warn", icon: <AlertTriangle /> },
  open: { tone: "warn", icon: <AlertTriangle /> },
  accepted_risk: { tone: "neutral", icon: <Minus /> },
  skipped: { tone: "neutral", icon: <Minus />, label: "Not scored" },
  cancelled: { tone: "neutral", icon: <Minus /> },
  queued: { tone: "neutral", icon: <CircleDashed /> },
  pending: { tone: "neutral", icon: <CircleDashed /> },
  unverified: { tone: "neutral", icon: <CircleDashed />, label: "Not tested" },
  running: { tone: "info", icon: <Loader2 className="animate-spin" /> },
};

/** A state is always an icon and a word, never colour alone. */
export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const state = STATES[status] ?? { tone: "neutral" as const, icon: null };
  return (
    <Badge tone={state.tone}>
      {state.icon}
      {label ?? state.label ?? humanize(status)}
    </Badge>
  );
}

const SEVERITY_TONES: Record<string, Tone> = { critical: "fail", high: "fail", medium: "warn" };

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <Badge
      tone={SEVERITY_TONES[severity] ?? "neutral"}
      className={cn(severity === "critical" && "bg-fail text-white dark:text-canvas")}
    >
      {humanize(severity)}
    </Badge>
  );
}

export const DemoBadge = () => <Badge title="Sample data created with the demo workspace">Demo data</Badge>;

const TICKS: Record<string, { name: string; className: string }> = {
  p: { name: "passed", className: "h-[55%] bg-pass-mark" },
  f: { name: "failed", className: "h-full bg-fail-mark" },
  e: { name: "with errors", className: "h-full border border-warn-mark" },
  s: { name: "not scored", className: "h-[25%] bg-skip-mark" },
  ".": { name: "waiting", className: "h-[25%] bg-line" },
};

export function describeStrip(strip: string) {
  const parts = Object.entries(TICKS)
    .map(([key, tick]) => [strip.split(key).length - 1, tick.name] as const)
    .filter(([count]) => count > 0)
    .map(([count, name]) => `${count} ${name}`);
  return `${plural(strip.length, "case")}: ${parts.join(", ")}`;
}

/**
 * One tick per test case, in dataset order. Failures stand taller than passes, so two runs of the same
 * dataset can be compared by eye and the strip still reads without colour.
 */
export function CaseStrip({
  strip,
  className,
  large,
  hero,
}: {
  strip: string;
  className?: string;
  large?: boolean;
  /** Fills the width it is given. */
  hero?: boolean;
}) {
  if (!strip) return null;
  return (
    <span
      role="img"
      aria-label={describeStrip(strip)}
      className={cn(
        "flex items-end",
        strip.length > 80 ? "gap-px" : "gap-0.5",
        hero ? "h-20 gap-1" : large ? "h-9" : "h-4",
        className,
      )}
    >
      {[...strip].map((key, index) => (
        <span
          key={index}
          className={cn(
            "min-w-px flex-1 rounded-[1px]",
            !hero && (large ? "max-w-3" : "max-w-1.5"),
            TICKS[key]?.className,
          )}
        />
      ))}
    </span>
  );
}

export function StripLegend() {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {(["p", "f", "e", "s"] as const).map((key) => (
        <li key={key} className="flex items-center gap-1.5">
          <span aria-hidden className="flex h-3 w-1.5 items-end">
            <span className={cn("w-full rounded-[1px]", TICKS[key]?.className)} />
          </span>
          {humanize(TICKS[key]?.name ?? "")}
        </li>
      ))}
    </ul>
  );
}
