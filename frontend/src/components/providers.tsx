"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { Tooltip } from "radix-ui";
import { type ReactNode, useState } from "react";
import { Toaster } from "sonner";

import { ApiError } from "@/lib/api/client";
import { SessionProvider } from "@/lib/session";

export function Providers({ children, nonce }: { children: ReactNode; nonce?: string }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 10_000,
            // A 4xx will not change by asking again.
            retry: (count, error) =>
              count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
          },
        },
      }),
  );
  return (
    <ThemeProvider attribute="class" defaultTheme="light" disableTransitionOnChange nonce={nonce}>
      <QueryClientProvider client={client}>
        <SessionProvider>
          <Tooltip.Provider delayDuration={200}>{children}</Tooltip.Provider>
        </SessionProvider>
      </QueryClientProvider>
      <Toaster
        position="bottom-right"
        toastOptions={{
          classNames: {
            toast: "!bg-raised !text-ink !border-line-strong !rounded-md !font-sans !shadow-lg",
            error: "!text-fail",
          },
        }}
      />
    </ThemeProvider>
  );
}
