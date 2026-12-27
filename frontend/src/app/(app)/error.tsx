"use client";

import { useEffect } from "react";

import { ErrorState } from "@/components/ui/display";

export default function ErrorPage({ error, reset }: { error: Error; reset: () => void }) {
  useEffect(() => console.error(error), [error]);
  return <ErrorState error={new Error("This page ran into a problem.")} retry={reset} />;
}
