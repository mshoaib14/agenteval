import Link from "next/link";

/** The mark is a small case strip: three passes and the failure you want to find. */
export function LogoMark({ className = "size-6" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <g className="fill-ink">
        <rect x="3" y="13" width="5" height="14" rx="1" />
        <rect x="10.5" y="13" width="5" height="14" rx="1" />
        <rect x="25" y="13" width="5" height="14" rx="1" />
      </g>
      <rect x="18" y="4" width="5" height="23" rx="1" className="fill-fail-mark" />
    </svg>
  );
}

export function Logo({ href = "/" }: { href?: string }) {
  return (
    <Link href={href} className="flex items-center gap-2 font-semibold tracking-tight">
      <LogoMark />
      AgentEval
    </Link>
  );
}
