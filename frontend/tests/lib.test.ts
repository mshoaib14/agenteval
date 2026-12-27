import { afterEach, describe, expect, it, vi } from "vitest";

import { toPayload, toValues } from "@/components/case-form";
import { connectionBody } from "@/components/connection-form";
import { describeStrip } from "@/components/status";
import { api, ApiError, buildQuery, setAccessToken, setSignedOutHandler } from "@/lib/api/client";
import type { CaseOut } from "@/lib/api/types";
import { CATALOG } from "@/lib/integrations";
import { safeNext } from "@/lib/navigation";
import { parseJson, splitLines, splitList } from "@/lib/parse";
import { emptyDraft, firstProblem, toBody, withMetrics } from "@/lib/profile";

describe("API client", () => {
  afterEach(() => setAccessToken(null));

  it("leaves empty filters out of the query", () => {
    expect(buildQuery({ status: "", search: "a b", limit: 25, metric: undefined })).toBe(
      "?search=a+b&limit=25",
    );
  });

  it("refreshes once for parallel requests with an expired token, then repeats them", async () => {
    let refreshes = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit) => {
        if (url.endsWith("/auth/refresh")) {
          refreshes += 1;
          return Response.json({ access_token: "new" });
        }
        const fresh = new Headers(init.headers).get("Authorization") === "Bearer new";
        return fresh
          ? Response.json({ url })
          : Response.json({ error: { code: "x", message: "" } }, { status: 401 });
      }),
    );
    setAccessToken("old");
    const [one, two] = await Promise.all([
      api.get<{ url: string }>("/projects"),
      api.get<{ url: string }>("/runs"),
    ]);
    expect([one.url, two.url]).toEqual(["/api/v1/projects", "/api/v1/runs"]);
    expect(refreshes).toBe(1);
  });

  it("signs out when the session cannot be refreshed", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ error: { code: "x", message: "" } }, { status: 401 })),
    );
    const signedOut = vi.fn();
    setSignedOutHandler(signedOut);
    await expect(api.get("/projects")).rejects.toBeInstanceOf(ApiError);
    expect(signedOut).toHaveBeenCalledOnce();
  });

  it("explains a lost connection and an answer that is not JSON", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(api.get("/projects")).rejects.toThrow("Could not reach the server");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response("<html>", { status: 502 })),
    );
    await expect(api.get("/projects")).rejects.toThrow("The API is not responding");
  });
});

describe("safeNext", () => {
  it("only follows paths inside the app", () => {
    expect(safeNext("/runs?x=1")).toBe("/runs?x=1");
    for (const unsafe of [
      "https://evil.example",
      "//evil.example",
      "/\\evil.example",
      "javascript:alert(1)",
      null,
    ])
      expect(safeNext(unsafe)).toBe("/dashboard");
  });
});

describe("text to lists", () => {
  it("splits, trims and removes repeats", () => {
    expect(splitList("a, b\n a,,")).toEqual(["a", "b"]);
    expect(splitLines("30 days, no more\n\n free ")).toEqual(["30 days, no more", "free"]);
  });
  it("reports JSON of the wrong shape", () => {
    expect(parseJson("[]", "array")).toEqual({ ok: true, value: [] });
    expect(parseJson("[]", "object")).toEqual({ ok: false, error: "Expected a JSON object." });
    expect(parseJson("{", "object").ok).toBe(false);
  });
});

describe("test case form", () => {
  it("keeps every field through an edit, also those that are not on the form", () => {
    const original = {
      name: "Refund",
      input: "Refund A-1",
      expected_output: null,
      reference_answer: "Done",
      context: [{ id: "a", text: "b" }],
      expected_documents: ["a"],
      expected_tool_calls: [{ name: "refund", arguments: { id: "A-1" } }],
      criteria: { must_include: ["Hello, you"], min_words: 3, max_words: 9, allowed_tools: ["refund"] },
      metadata: { owner: "support" },
      tags: ["x", "y"],
    } as unknown as CaseOut;
    expect(toPayload(toValues(original), original)).toMatchObject(original);
  });
  it("tells “no tools allowed” from “any tool”", () => {
    expect(toPayload(toValues()).criteria.allowed_tools).toBeNull();
    expect(toPayload({ ...toValues(), no_tools: true }).criteria.allowed_tools).toEqual([]);
  });
});

describe("profile draft", () => {
  const draft = withMetrics(emptyDraft("p", "d"), [{ key: "faithfulness" }, { key: "exact_match" }]);
  it("names the first problem", () => {
    expect(firstProblem(emptyDraft())).toBe("Choose a project.");
    expect(firstProblem(emptyDraft("p", "d"))).toBe("Choose at least one metric.");
    expect(firstProblem(draft)).toBe("Name this profile.");
    expect(firstProblem({ ...draft, name: "x" })).toBeNull();
    expect(firstProblem(withMetrics(draft, [{ key: "faithfulness", required: false }]))).toMatch("required");
  });
  it("drops the gate of a removed metric", () => {
    const gate = { metric: "faithfulness", operator: ">=" as const, value: 0.9, blocking: true };
    const gated = { ...draft, settings: { ...draft.settings, gates: [...draft.settings.gates, gate] } };
    expect(withMetrics(gated, [{ key: "exact_match" }]).settings.gates.map((item) => item.metric)).toEqual([
      "pass_rate",
    ]);
  });
  it("sends unset choices as null", () => {
    expect(toBody({ ...draft, name: " x " })).toMatchObject({
      name: "x",
      project_version_id: null,
      model: null,
    });
  });
});

describe("connection form", () => {
  it("leaves the stored secret alone when the field stays empty", () => {
    const entry = CATALOG.find((item) => item.kind === "openai")!;
    const saved = { id: "1", name: "OpenAI", config: {}, default_model: "" } as never;
    const body = connectionBody(
      entry,
      { name: "OpenAI", secret: "", default_model: "m", base_url: "" },
      saved,
      false,
    );
    expect(JSON.stringify(body)).not.toContain('"api_key":""');
    expect(JSON.stringify(connectionBody(entry, { name: "a", secret: "sk-1" }, saved, false))).toContain(
      "sk-1",
    );
  });
});

it("describes a case strip for screen readers", () => {
  expect(describeStrip("ppfe")).toMatch(/2 passed.*1 failed.*1/);
});
