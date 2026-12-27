import { useSyncExternalStore } from "react";
import { vi } from "vitest";

/** A stand-in for the Next.js router. push and replace change the location that the hooks return. */
let location = new URL("http://localhost:3000/");
const listeners = new Set<() => void>();
const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
export const goTo = (path: string) => {
  location = new URL(path, location);
  // useUrlState reads the real address bar.
  window.history.replaceState(null, "", location);
  listeners.forEach((listener) => listener());
};
const useLocation = () =>
  useSyncExternalStore(
    subscribe,
    () => location.href,
    () => location.href,
  );

export const router = {
  push: vi.fn(goTo),
  replace: vi.fn(goTo),
  refresh: vi.fn(),
  back: vi.fn(),
  prefetch: vi.fn(),
};

export const navigation = {
  useRouter: () => router,
  usePathname: () => new URL(useLocation()).pathname,
  useSearchParams: () => new URL(useLocation()).searchParams,
  useParams: () => ({}),
};

export function resetNavigation() {
  goTo("/");
  // Set again each time, because Vitest restores mocks between tests.
  router.push.mockReset().mockImplementation(goTo);
  router.replace.mockReset().mockImplementation(goTo);
}

export const currentPath = () => location.pathname + location.search;
