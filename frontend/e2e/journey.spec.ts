import { randomUUID } from "node:crypto";

import { expect, type Page, test } from "@playwright/test";

const PROMPT = "You are a support agent. Answer from the policy.";

const DOCUMENTS = [
  { id: "returns", title: "Returns", text: "Items can be returned within 30 days of delivery." },
  { id: "shipping", title: "Shipping", text: "Standard shipping takes four business days." },
];

const CASES = [
  {
    name: "Return window",
    input: "When can items be returned?",
    reference_answer: "Items can be returned within 30 days of delivery.",
    expected_documents: ["returns"],
  },
  {
    name: "Shipping time",
    input: "How long does standard shipping take?",
    reference_answer: "Standard shipping takes four business days.",
    expected_documents: ["shipping"],
  },
];

async function register(page: Page) {
  await page.goto("/");
  await page.getByRole("link", { name: "Create account" }).first().click();
  await page.getByLabel("Name").fill("Ada Park");
  await page.getByLabel("Work email").fill(`e2e-${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill("four unrelated words here");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.waitForURL("**/onboarding");
  await page.getByLabel("Workspace name").fill("Journey Inc");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await page.getByRole("button", { name: "Skip" }).click();
  await page.waitForURL("**/dashboard");
}

const open = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Main" }).getByRole("link", { name }).click();

async function addVersion(page: Page, label: string, documents: unknown) {
  await page.getByRole("tab", { name: "Versions" }).click();
  await page.getByRole("button", { name: "New version" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Version label").fill(label);
  await dialog.getByLabel("System prompt").fill(PROMPT);
  await page.evaluate((text) => navigator.clipboard.writeText(text), JSON.stringify(documents));
  await dialog.getByRole("group", { name: "Knowledge documents" }).locator(".view-lines").click();
  await page.keyboard.press("ControlOrMeta+A");
  await page.keyboard.press("ControlOrMeta+V");
  await dialog.getByRole("button", { name: "Create version" }).click();
  await expect(page.getByRole("cell", { name: label, exact: true })).toBeVisible();
}

test("from registration to a caught regression", async ({ page }) => {
  await test.step("create an account and a workspace", async () => {
    await register(page);
    await expect(page.getByRole("button", { name: "Switch workspace" })).toContainText("Journey Inc");
  });

  await test.step("create a project with two versions", async () => {
    await open(page, "Projects");
    await page.getByRole("button", { name: "New project" }).click();
    await page.getByLabel("Name").fill("Support assistant");
    await page.getByLabel("Type").last().selectOption("rag_app");
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(page.getByRole("heading", { name: "Support assistant" })).toBeVisible();
    await addVersion(page, "1.0", DOCUMENTS);
    // The second version loses a document, so one answer must break.
    await addVersion(page, "1.1", DOCUMENTS.slice(1));
  });

  await test.step("create a dataset and import cases", async () => {
    await open(page, "Datasets");
    await page.getByRole("button", { name: "New dataset" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill("Policy questions");
    await dialog.getByLabel("Category").selectOption("rag");
    await dialog.getByRole("button", { name: "Create dataset" }).click();
    await page.getByRole("link", { name: "Import" }).click();
    const jsonl = CASES.map((item) => JSON.stringify(item)).join("\n");
    await page
      .locator("input[type=file]")
      .setInputFiles({ name: "cases.jsonl", mimeType: "application/jsonl", buffer: Buffer.from(jsonl) });
    await page.getByRole("button", { name: /^Import 2 cases/ }).click();
    await expect(page.getByText("Return window")).toBeVisible();
  });

  await test.step("configure and run an evaluation", async () => {
    await open(page, "Evaluations");
    await page.getByRole("link", { name: "New evaluation" }).first().click();
    await page.waitForURL("**/evaluations/new");
    await page.getByLabel("Project").selectOption({ label: "Support assistant" });
    await page.getByLabel("Version").selectOption({ label: "1.0" });
    await page.getByLabel("Dataset").selectOption({ label: "Policy questions (2 cases, shared)" });
    await page.getByLabel("Profile name").fill("Release gate");
    await page.getByRole("button", { name: "Save and run" }).click();
    await expect(page.getByText("2 passed, 0 failed")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Gate passed")).toBeVisible();
  });

  await test.step("make it the baseline", async () => {
    await page.getByRole("button", { name: "Set as baseline" }).click();
    await expect(page.getByText(/baseline/i).first()).toBeVisible();
  });

  await test.step("run the broken version", async () => {
    await open(page, "Evaluations");
    await page.getByRole("link", { name: "Profiles" }).click();
    await page.getByRole("link", { name: "Release gate" }).click();
    await page.getByLabel("Version").selectOption({ label: "1.1" });
    await page.getByRole("button", { name: "Save and run" }).click();
    await expect(page.getByText("1 passed, 1 failed")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByText("Gate failed")).toBeVisible();
  });

  await test.step("inspect the failed case", async () => {
    await page.getByRole("link", { name: "Return window" }).click();
    await expect(page.getByRole("heading", { name: "Actual output" })).toBeVisible();
    await expect(page.getByText("I don't have enough information to answer that.")).toBeVisible();
    await page.goBack();
  });

  await test.step("review the regression", async () => {
    await page.getByRole("link", { name: "Open the comparison" }).click();
    await expect(page.getByRole("heading", { name: "Do not release" })).toBeVisible();
    await expect(
      page.getByRole("cell", { name: /Return window.*Passed in the baseline, fails now/ }),
    ).toBeVisible();
    await open(page, "Regressions");
    await expect(page.getByRole("cell", { name: "Failed" }).first()).toBeVisible();
  });

  await test.step("compare the versions in an experiment", async () => {
    await open(page, "Experiments");
    await page.getByRole("link", { name: "New experiment" }).first().click();
    await page.waitForURL("**/experiments/new");
    await page.getByLabel("Name", { exact: true }).first().fill("Does the index matter?");
    await page.getByLabel("Profile").selectOption({ label: "Release gate" });
    await page.getByLabel("Version").nth(0).selectOption({ label: "1.0" });
    await page.getByLabel("Version").nth(1).selectOption({ label: "1.1" });
    await page.getByRole("button", { name: "Start experiment" }).click();
    await expect(page.getByText("Too few cases to tell")).toBeVisible({ timeout: 30_000 });
  });

  await test.step("sign out", async () => {
    await page.getByRole("button", { name: "Account" }).click();
    await page.getByRole("menuitem", { name: /sign out/i }).click();
    await page.waitForURL("**/login?next=*");
    await page.goto("/dashboard");
    await page.waitForURL("**/login?next=%2Fdashboard");
  });
});
