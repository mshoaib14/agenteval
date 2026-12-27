import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import LoginPage from "@/app/(auth)/login/page";
import RegisterPage from "@/app/(auth)/register/page";
import { AppShell } from "@/components/shell";

import { failure, membership, renderApp, session } from "./app";
import { currentPath, goTo, router } from "./navigation";

describe("sign in", () => {
  it("checks the form before it calls the API", async () => {
    const { user, sent } = renderApp(<LoginPage />, { role: null });
    await user.type(await screen.findByLabelText("Email"), "ada");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Enter your password.")).toBeVisible();
    expect(screen.getByLabelText("Email")).toBeInvalid();
    expect(sent("POST /auth/login")).toHaveLength(0);
  });

  it("shows why it was refused, then opens the page the user wanted", async () => {
    goTo("/login?next=/regressions");
    let attempts = 0;
    const { user, sent } = renderApp(<LoginPage />, {
      role: null,
      routes: {
        "POST /auth/login": () =>
          (attempts += 1) === 1
            ? failure(401, "invalid_credentials", "The email or password is wrong.")
            : session(membership("viewer")),
      },
    });
    await user.type(await screen.findByLabelText("Email"), "ada@example.com");
    await user.type(screen.getByLabelText("Password"), "correct horse{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("The email or password is wrong.");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.replace.mock.calls[0]).toEqual(["/regressions"]));
    expect(sent("POST /auth/login")[1]?.body).toEqual({
      email: "ada@example.com",
      password: "correct horse",
    });
  });

  it("offers the demo only where it is switched on", async () => {
    renderApp(<LoginPage />, {
      role: null,
      routes: { "GET /config": { demo_mode: true, registration_enabled: true } },
    });
    expect(await screen.findByRole("button", { name: "Open the demo" })).toBeVisible();
  });
});

it("asks a new user without a workspace to create one", async () => {
  const { user } = renderApp(<RegisterPage />, { role: null, routes: { "POST /auth/register": session() } });
  await user.type(await screen.findByLabelText("Name"), "Ada Park");
  await user.type(screen.getByLabelText("Work email"), "ada@example.com");
  await user.type(screen.getByLabelText("Password"), "a long enough password");
  await user.click(screen.getByRole("button", { name: /create account/i }));
  await waitFor(() => expect(currentPath()).toBe("/onboarding"));
});

describe("app shell", () => {
  it("sends signed-out visitors to the sign-in page and remembers where they were", async () => {
    goTo("/datasets");
    renderApp(<AppShell>secret</AppShell>, { role: null });
    await waitFor(() => expect(router.replace.mock.calls[0]).toEqual(["/login?next=%2Fdatasets"]));
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
  });

  it("marks the current page and switches workspaces", async () => {
    goTo("/datasets/1");
    const { user } = renderApp(<AppShell>content</AppShell>, {
      routes: { "POST /auth/refresh": session(membership("owner"), membership("viewer", "Globex", "org-2")) },
    });
    expect(await screen.findByRole("link", { name: "Datasets" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Projects" })).not.toHaveAttribute("aria-current");
    await user.click(screen.getByRole("button", { name: "Switch workspace" }));
    await user.click(await screen.findByRole("menuitem", { name: "Globex" }));
    await waitFor(() => expect(currentPath()).toBe("/dashboard"));
    expect(screen.getByRole("button", { name: "Switch workspace" })).toHaveTextContent("GlobexViewer");
    expect(localStorage.getItem("agenteval.organization")).toBe("org-2");
  });

  it("offers a retry when the API is down", async () => {
    renderApp(<AppShell>content</AppShell>, {
      routes: { "POST /auth/refresh": failure(503, "unavailable", "Down.") },
    });
    expect(await screen.findByRole("button", { name: /try again/i })).toBeVisible();
  });
});
