/** A path inside the app to go to after signing in. Anything that could leave the site is ignored. */
export function safeNext(next: string | null): string {
  if (!next || !next.startsWith("/") || /^\/[/\\]/.test(next)) return "/dashboard";
  const url = new URL(next, "http://app.invalid");
  return url.host === "app.invalid" ? url.pathname + url.search : "/dashboard";
}
