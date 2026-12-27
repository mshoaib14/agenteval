"use client";

import type { ReactNode } from "react";

import { MarketingHeader } from "@/components/marketing/header";
import { AppShell } from "@/components/shell";
import { useSession } from "@/lib/session";

/** Public documentation. Signed-in readers keep their sidebar. */
export default function Layout({ children }: { children: ReactNode }) {
  const { status, current } = useSession();
  if (status === "signed-in" && current) return <AppShell>{children}</AppShell>;
  return (
    <>
      <MarketingHeader />
      <main className="mx-auto max-w-[1200px] px-5 py-8 sm:px-8">{children}</main>
    </>
  );
}
