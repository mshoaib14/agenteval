import Link from "next/link";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="mx-auto max-w-md space-y-4 px-5 py-24">
      <Logo />
      <h1 className="text-2xl font-semibold">This page does not exist</h1>
      <p className="text-ink-2">The link may be old, or the address has a typing mistake.</p>
      <Button asChild>
        <Link href="/dashboard">Go to the dashboard</Link>
      </Button>
    </main>
  );
}
