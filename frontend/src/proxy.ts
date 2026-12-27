import { type NextRequest, NextResponse } from "next/server";

const API_PREFIXES = ["/api/v1/", "/api/docs", "/api/openapi.json"];

/** Forwards /api to the backend, so the browser sees one origin, and sets the content security policy. */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (API_PREFIXES.some((prefix) => pathname.startsWith(prefix))) {
    // Read at request time, so one image works in every environment.
    const backend = process.env.API_INTERNAL_URL ?? "http://localhost:8000";
    return NextResponse.rewrite(new URL(pathname + search, backend));
  }

  const nonce = btoa(crypto.randomUUID());
  const development = process.env.NODE_ENV === "development";
  const policy = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src 'self'${development ? " ws:" : ""}`,
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  response.headers.set("Permissions-Policy", "camera=(), microphone=(), geolocation=()");
  return response;
}

export const config = { matcher: ["/((?!_next/static|_next/image|monaco/|images/|icon.svg).*)"] };
