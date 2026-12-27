import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { Providers } from "@/components/providers";
import { type Role, useSession } from "@/lib/session";

export interface Call {
  method: string;
  path: string;
  query: Record<string, string>;
  headers: Headers;
  body: unknown;
}
type Handler = unknown | ((call: Call) => unknown);

/** A response that is not 200. */
export class Reply {
  constructor(
    readonly status: number,
    readonly body: unknown,
  ) {}
}
export const failure = (status: number, code: string, message: string) =>
  new Reply(status, { error: { code, message, details: null, request_id: "test" } });

const DATE = "2026-01-05T10:00:00Z";
export const membership = (role: Role, name = "Acme", id = "org-1") => ({
  role,
  organization: { id, name, slug: name.toLowerCase(), plan: "self_hosted", is_demo: false, created_at: DATE },
});
export const session = (...memberships: ReturnType<typeof membership>[]) => ({
  access_token: "access-token",
  token_type: "bearer",
  expires_in: 900,
  user: { id: "user-1", email: "ada@example.com", name: "Ada Park", is_demo: false, created_at: DATE },
  memberships,
});
export const page = <T,>(items: T[]) => ({ items, total: items.length, limit: 25, offset: 0 });

/** Like the app shell, waits for the session before it shows a page. */
function Ready({ children }: { children: ReactElement }) {
  return useSession().status === "loading" ? null : children;
}

/** Renders inside the real providers, with fetch answered from `routes` ("METHOD /path"). Unknown routes fail. */
export function renderApp(
  ui: ReactElement,
  options: { role?: Role | null; routes?: Record<string, Handler> } = {},
) {
  const { role = "owner", routes = {} } = options;
  const calls: Call[] = [];
  const table: Record<string, Handler> = {
    "POST /auth/refresh": role ? session(membership(role)) : failure(401, "unauthorized", "Sign in."),
    "GET /config": { demo_mode: false, registration_enabled: true },
    ...routes,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const { pathname, searchParams } = new URL(url, "http://localhost:3000");
      const call: Call = {
        method: init.method ?? "GET",
        path: pathname.replace("/api/v1", ""),
        query: Object.fromEntries(searchParams),
        headers: new Headers(init.headers),
        body: typeof init.body === "string" ? JSON.parse(init.body) : init.body,
      };
      calls.push(call);
      const key = `${call.method} ${call.path}`;
      if (!(key in table)) throw new Error(`No route for ${key}`);
      const handler = table[key];
      const result = typeof handler === "function" ? (handler as (call: Call) => unknown)(call) : handler;
      return result instanceof Reply
        ? Response.json(result.body, { status: result.status })
        : Response.json(result);
    }),
  );
  const user = userEvent.setup();
  return {
    user,
    calls,
    sent: (key: string) => calls.filter((call) => `${call.method} ${call.path}` === key),
    ...render(
      <Providers>
        <Ready>{ui}</Ready>
      </Providers>,
    ),
  };
}
