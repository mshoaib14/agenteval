"use client";

import Link from "next/link";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { REPOSITORY } from "@/lib/links";
import { useSession } from "@/lib/session";

export function MarketingHeader() {
  const { status } = useSession();
  return (
    <header className="border-b border-line">
      <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
        <div className="flex items-center gap-8">
          <Logo />
          <nav aria-label="Site" className="hidden gap-6 text-ink-2 md:flex">
            <Link href="/#capabilities" className="hover:text-ink">
              Capabilities
            </Link>
            <Link href="/#pipeline" className="hover:text-ink">
              CI/CD
            </Link>
            <Link href="/docs" className="hover:text-ink">
              Documentation
            </Link>
            <a href={REPOSITORY} className="hover:text-ink">
              GitHub
            </a>
          </nav>
        </div>
        <div className="flex gap-2">
          {status === "signed-in" ? (
            <Button asChild variant="primary">
              <Link href="/dashboard">Open dashboard</Link>
            </Button>
          ) : (
            <>
              <Button asChild variant="ghost">
                <Link href="/login">Sign in</Link>
              </Button>
              <Button asChild variant="primary" className="hidden sm:inline-flex">
                <Link href="/register">Create account</Link>
              </Button>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
