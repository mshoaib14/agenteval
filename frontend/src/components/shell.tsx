"use client";

import {
  BookOpen,
  Building2,
  ChartLine,
  ChevronsUpDown,
  Check,
  Database,
  FlaskConical,
  Folder,
  KeyRound,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu as MenuIcon,
  Plug,
  Plus,
  ShieldCheck,
  SlidersHorizontal,
  TrendingDown,
  User,
  Users,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Dialog as RadixDialog } from "radix-ui";
import { type ReactNode, useEffect, useState } from "react";

import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/display";
import { Menu, MenuItem, MenuLabel, MenuSeparator } from "@/components/ui/menu";
import { useSession } from "@/lib/session";
import { cn, humanize } from "@/lib/utils";

export const NAVIGATION = [
  { title: "Overview", items: [{ href: "/dashboard", label: "Dashboard", icon: LayoutDashboard }] },
  {
    title: "Workspace",
    items: [
      { href: "/projects", label: "Projects", icon: Folder },
      { href: "/datasets", label: "Datasets", icon: Database },
      { href: "/evaluations", label: "Evaluations", icon: ListChecks },
      { href: "/experiments", label: "Experiments", icon: FlaskConical },
    ],
  },
  {
    title: "Quality",
    items: [
      { href: "/regressions", label: "Regressions", icon: TrendingDown },
      { href: "/security", label: "Security", icon: ShieldCheck },
      { href: "/analytics", label: "Analytics", icon: ChartLine },
    ],
  },
  {
    title: "Developer",
    items: [
      { href: "/integrations", label: "Integrations", icon: Plug },
      { href: "/api-keys", label: "API keys", icon: KeyRound },
      { href: "/docs", label: "Documentation", icon: BookOpen },
    ],
  },
  {
    title: "Settings",
    items: [
      { href: "/settings/organization", label: "Organization", icon: Building2 },
      { href: "/settings/members", label: "Members", icon: Users },
      { href: "/settings/preferences", label: "Preferences", icon: SlidersHorizontal },
    ],
  },
];

function WorkspaceSwitcher() {
  const { current, memberships, switchTo, user } = useSession();
  const router = useRouter();
  return (
    <Menu
      align="start"
      className="w-56"
      trigger={
        <button
          aria-label="Switch workspace"
          className="flex w-full items-center justify-between gap-2 rounded-md border border-line-strong bg-raised px-2.5 py-1.5 text-left hover:bg-hover"
        >
          <span className="min-w-0">
            <span className="block truncate text-[13px] font-medium">{current?.organization.name}</span>
            <span className="block text-xs text-ink-3">{current && humanize(current.role)}</span>
          </span>
          <ChevronsUpDown className="size-4 shrink-0 text-ink-3" />
        </button>
      }
    >
      <MenuLabel>Workspaces</MenuLabel>
      {memberships.map(({ organization }) => (
        <MenuItem key={organization.id} onSelect={() => switchTo(organization.id)}>
          <span className="flex-1 truncate">{organization.name}</span>
          {organization.id === current?.organization.id && <Check />}
        </MenuItem>
      ))}
      {!user?.is_demo && (
        <>
          <MenuSeparator />
          <MenuItem onSelect={() => router.push("/onboarding")}>
            <Plus /> New workspace
          </MenuItem>
        </>
      )}
    </Menu>
  );
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { user, signOut } = useSession();
  const router = useRouter();
  return (
    <div className="flex h-full flex-col gap-4 bg-panel p-3">
      <div className="px-1.5 pt-1">
        <Logo href="/dashboard" />
      </div>
      <WorkspaceSwitcher />
      <nav aria-label="Main" className="flex-1 space-y-4 overflow-y-auto">
        {NAVIGATION.map((group) => (
          <div key={group.title}>
            <h2 className="mb-1 px-2 text-xs text-ink-3">{group.title}</h2>
            <ul>
              {group.items.map(({ href, label, icon: Icon }) => {
                const active = pathname === href || pathname.startsWith(`${href}/`);
                return (
                  <li key={href}>
                    <Link
                      href={href}
                      onClick={onNavigate}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-md px-2 py-1.5 text-[13px] text-ink-2 hover:bg-hover hover:text-ink",
                        active && "bg-hover font-medium text-ink",
                      )}
                    >
                      <Icon aria-hidden className={cn("size-4", active ? "text-ink" : "text-ink-3")} />
                      {label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <Menu
        align="start"
        className="w-56"
        trigger={
          <button
            aria-label="Account"
            className="flex w-full items-center gap-2 rounded-md p-1.5 text-left hover:bg-hover"
          >
            <span
              aria-hidden
              className="flex size-7 items-center justify-center rounded-full bg-line text-xs font-semibold"
            >
              {user?.name.charAt(0).toUpperCase()}
            </span>
            <span className="min-w-0 text-[13px]">
              <span className="block truncate font-medium">{user?.name}</span>
              <span className="block truncate text-xs text-ink-3">{user?.email}</span>
            </span>
          </button>
        }
      >
        <MenuItem
          onSelect={() => {
            onNavigate?.();
            router.push("/settings/preferences");
          }}
        >
          <User /> Profile and preferences
        </MenuItem>
        <MenuItem onSelect={() => void signOut()}>
          <LogOut /> Sign out
        </MenuItem>
      </Menu>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { status, current, reload } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (status === "signed-out") router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    if (status === "signed-in" && !current) router.replace("/onboarding");
  }, [status, current, router, pathname]);

  if (status === "unavailable")
    return (
      <main className="mx-auto max-w-lg px-4 py-24">
        <ErrorState error={new Error("The AgentEval API is not responding.")} retry={reload} />
      </main>
    );
  if (status !== "signed-in" || !current)
    return (
      <div role="status" className="flex h-screen items-center justify-center text-ink-3">
        Loading your workspace
      </div>
    );

  return (
    <div className="min-h-screen lg:pl-60">
      <a
        href="#content"
        className="sr-only z-50 rounded bg-primary px-3 py-2 text-primary-ink focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 hidden w-60 border-r border-line lg:block">
        <Sidebar />
      </aside>
      <header className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-canvas px-4 py-2.5 lg:hidden">
        <Logo href="/dashboard" />
        <RadixDialog.Root open={open} onOpenChange={setOpen}>
          <RadixDialog.Trigger asChild>
            <Button variant="ghost" size="icon" aria-label="Open menu">
              <MenuIcon />
            </Button>
          </RadixDialog.Trigger>
          <RadixDialog.Portal>
            <RadixDialog.Overlay className="fixed inset-0 z-40 bg-black/40" />
            <RadixDialog.Content
              aria-describedby={undefined}
              className="fixed inset-y-0 left-0 z-50 w-72 border-r border-line"
            >
              <RadixDialog.Title className="sr-only">Menu</RadixDialog.Title>
              <Sidebar onNavigate={() => setOpen(false)} />
            </RadixDialog.Content>
          </RadixDialog.Portal>
        </RadixDialog.Root>
      </header>
      {/* A new workspace remounts the page, so no state carries over from the previous one. */}
      <main
        id="content"
        key={current.organization.id}
        className="mx-auto max-w-[1320px] px-4 py-6 sm:px-8 sm:py-7"
      >
        {children}
      </main>
    </div>
  );
}
