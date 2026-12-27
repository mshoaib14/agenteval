import type { Paired } from "@/lib/api/types";
import { cn } from "@/lib/utils";

import { Badge } from "./ui/display";

const signed = (value: number, digits = 3) => `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(digits)}`;

export function PairedDifference({ paired }: { paired: Paired }) {
  if (paired.mean_difference === null) return <span className="text-ink-3">–</span>;
  return (
    <span>
      {signed(paired.mean_difference)}
      {paired.ci_low !== null && paired.ci_high !== null && (
        <span className="text-ink-3">
          {" "}
          (95% interval {signed(paired.ci_low)} to {signed(paired.ci_high)})
        </span>
      )}
    </span>
  );
}

const VERDICTS: Record<Paired["verdict"], string> = {
  higher: "Higher",
  lower: "Lower",
  no_clear_difference: "No clear difference",
  insufficient_data: "Too few cases to tell",
};

/** Colour appears only when the interval excludes zero, so noise never looks like a result. */
export function VerdictBadge({ verdict }: { verdict: Paired["verdict"] }) {
  return (
    <Badge tone={verdict === "higher" ? "pass" : verdict === "lower" ? "fail" : "neutral"}>
      {VERDICTS[verdict]}
    </Badge>
  );
}

/** Relative change where lower is better. Rises of more than 10% are marked. */
export function RelativeChange({
  baseline,
  candidate,
}: {
  baseline: number | null;
  candidate: number | null;
}) {
  if (baseline === null || candidate === null || baseline === 0) return <span className="text-ink-3">–</span>;
  const change = candidate / baseline - 1;
  return (
    <span className={cn(change > 0.1 && "text-warn")}>
      {change >= 0 ? "+" : "−"}
      {Math.abs(change * 100).toFixed(0)}%
    </span>
  );
}
