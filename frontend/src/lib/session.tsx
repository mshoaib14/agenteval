"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { api, refreshSession, setAccessToken, setOrganization, setSignedOutHandler } from "@/lib/api/client";
import type { MembershipOut, SessionOut, UserOut } from "@/lib/api/types";

const STORAGE_KEY = "agenteval.organization";
const RANK = { viewer: 0, developer: 1, admin: 2, owner: 3 };

export type Role = keyof typeof RANK;

interface Session {
  status: "loading" | "signed-out" | "signed-in" | "unavailable";
  user: UserOut | null;
  memberships: MembershipOut[];
  current: MembershipOut | null;
  /** Whether the user has at least this role. The API enforces the same rule; this only hides controls. */
  can: (role: Role) => boolean;
  signIn: (session: SessionOut) => void;
  signOut: () => Promise<void>;
  switchTo: (organizationId: string) => void;
  addMembership: (membership: MembershipOut) => void;
  updateUser: (user: UserOut) => void;
  reload: () => Promise<void>;
}

const SessionContext = createContext<Session | null>(null);

function pick(memberships: MembershipOut[], preferred: string | null) {
  return memberships.find((item) => item.organization.id === preferred) ?? memberships[0] ?? null;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const router = useRouter();
  const [status, setStatus] = useState<Session["status"]>("loading");
  const [user, setUser] = useState<UserOut | null>(null);
  const [memberships, setMemberships] = useState<MembershipOut[]>([]);
  const [current, setCurrent] = useState<MembershipOut | null>(null);

  const select = useCallback(
    (membership: MembershipOut | null) => {
      // The header must change before any query of the new workspace starts.
      setOrganization(membership?.organization.id ?? null);
      if (membership) localStorage.setItem(STORAGE_KEY, membership.organization.id);
      client.clear();
      setCurrent(membership);
    },
    [client],
  );

  const signIn = useCallback(
    (session: SessionOut) => {
      setAccessToken(session.access_token);
      setUser(session.user);
      setMemberships(session.memberships);
      select(pick(session.memberships, localStorage.getItem(STORAGE_KEY)));
      setStatus("signed-in");
    },
    [select],
  );

  const clear = useCallback(() => {
    setAccessToken(null);
    setUser(null);
    setMemberships([]);
    select(null);
    setStatus("signed-out");
  }, [select]);

  const reload = useCallback(async () => {
    try {
      const session = await refreshSession();
      if (session) signIn(session);
      else clear();
    } catch {
      setStatus("unavailable");
    }
  }, [clear, signIn]);

  useEffect(() => {
    setSignedOutHandler(clear);
    // Restores the session from the refresh cookie on page load.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void reload();
  }, [clear, reload]);

  const value = useMemo<Session>(
    () => ({
      status,
      user,
      memberships,
      current,
      can: (role) => current !== null && RANK[current.role] >= RANK[role],
      signIn,
      signOut: async () => {
        await api.post("/auth/logout").catch(() => undefined);
        // The app shell sends signed-out visitors to the sign-in page.
        clear();
      },
      switchTo: (id) => {
        select(pick(memberships, id));
        router.push("/dashboard");
      },
      addMembership: (membership) => {
        setMemberships((items) => [
          ...items.filter((item) => item.organization.id !== membership.organization.id),
          membership,
        ]);
        select(membership);
      },
      updateUser: setUser,
      reload,
    }),
    [status, user, memberships, current, signIn, clear, router, select, reload],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider");
  return session;
}
