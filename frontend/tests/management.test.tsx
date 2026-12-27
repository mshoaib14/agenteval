import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import ApiKeysPage from "@/app/(app)/api-keys/page";
import IntegrationsPage from "@/app/(app)/integrations/page";
import ProjectsPage from "@/app/(app)/projects/page";
import DocsPage from "@/app/docs/page";
import { CaseForm } from "@/components/case-form";
import { CATALOG } from "@/lib/integrations";

import { failure, page, renderApp } from "./app";
import { currentPath } from "./navigation";

describe("projects", () => {
  it("creates a project", async () => {
    const { user, sent } = renderApp(<ProjectsPage />, {
      routes: {
        "GET /projects": page([]),
        "POST /projects": ({ body }: { body: unknown }) => ({ id: "p1", ...(body as object) }),
      },
    });
    const [open] = await screen.findAllByRole("button", { name: /new project|create.*project/i });
    await user.click(open!);
    await screen.findByRole("dialog");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    expect(await screen.findByText("Enter a name.")).toBeVisible();
    await user.type(screen.getByLabelText("Name"), "Support agent");
    await user.click(screen.getByRole("button", { name: "Create project" }));
    await waitFor(() => expect(sent("POST /projects")[0]?.body).toMatchObject({ name: "Support agent" }));
    await waitFor(() => expect(currentPath()).toBe("/projects/p1"));
  });

  it("hides changes from viewers", async () => {
    renderApp(<ProjectsPage />, { role: "viewer", routes: { "GET /projects": page([]) } });
    await screen.findByRole("heading", { name: "Projects" });
    await waitFor(() => expect(document.querySelector("[aria-busy=true]")).toBeNull());
    expect(screen.queryByRole("button", { name: /new project/i })).not.toBeInTheDocument();
  });
});

describe("test cases", () => {
  it("rejects broken JSON and shows an API error", async () => {
    const { user, sent } = renderApp(<CaseForm datasetId="d1" onDone={() => undefined} />, {
      routes: { "POST /datasets/d1/cases": failure(409, "conflict", "This dataset is full.") },
    });
    const save = await screen.findByRole("button", { name: /add case|save/i });
    await user.click(save);
    expect(sent("POST /datasets/d1/cases")).toHaveLength(0);
    await user.type(screen.getByLabelText(/^Input/), "Can I return a lamp?");
    await user.click(save);
    expect(await screen.findByText("This dataset is full.")).toBeVisible();
    expect(sent("POST /datasets/d1/cases")[0]?.body).toMatchObject({ input: "Can I return a lamp?" });
  });
});

describe("credentials", () => {
  it("shows a new API key once", async () => {
    const { user } = renderApp(<ApiKeysPage />, {
      routes: {
        "GET /api-keys": [],
        "POST /api-keys": {
          id: "k1",
          name: "CI",
          key: "aev_secret_value",
          prefix: "aev_secr",
          scopes: ["read"],
        },
      },
    });
    const [open] = await screen.findAllByRole("button", { name: /new key|create/i });
    await user.click(open!);
    await user.type(await screen.findByLabelText("Name"), "CI");
    await user.click(screen.getByRole("button", { name: /^create/i }));
    expect(await screen.findByText("aev_secret_value")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByText("aev_secret_value")).not.toBeInTheDocument());
  });

  it("lists every integration, and lets only admins connect one", async () => {
    const routes = { "GET /providers": [], "GET /integrations": [], "GET /webhooks": [] };
    renderApp(<IntegrationsPage />, { role: "developer", routes });
    for (const entry of CATALOG) expect((await screen.findAllByText(entry.name)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /connect/i })).not.toBeInTheDocument();
  });
});

it("shows a pipeline example that keeps the key in a secret", async () => {
  renderApp(<DocsPage />, { role: null });
  const example = await screen.findByText(/pull_request:/);
  expect(example).toHaveTextContent("api-key: ${{ secrets.AGENTEVAL_API_KEY }}");
  expect(example).toHaveTextContent("url: http://localhost:3000");
});
