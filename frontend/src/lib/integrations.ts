/** What can be connected. Providers run or judge evaluations; the others exchange data with a tool. */

export type ProviderKind = "openai" | "anthropic" | "http";
export type IntegrationKind = "langfuse" | "deepeval" | "ragas" | "promptfoo" | "github" | "mcp";
export type ConnectionKind = ProviderKind | IntegrationKind;

export interface ConnectionField {
  key: string;
  label: string;
  placeholder?: string;
  hint?: string;
  required?: boolean;
  type?: "url" | "text";
}

export interface CatalogEntry {
  kind: ConnectionKind;
  provider: boolean;
  name: string;
  description: string;
  secret?: { label: string; required: boolean; hint?: string };
  fields: ConnectionField[];
  /** Shown on the form. */
  note?: string;
}

const URL_HINT = "Must be a public https address, unless your administrator allowed others.";

export const CATALOG: CatalogEntry[] = [
  {
    kind: "openai",
    provider: true,
    name: "OpenAI",
    description: "Test or judge with OpenAI models, or any server with a compatible Responses API.",
    secret: { label: "API key", required: true },
    fields: [
      { key: "default_model", label: "Default model", hint: "The exact model id your account can use." },
      { key: "base_url", label: "Base URL", type: "url", hint: `Only for compatible servers. ${URL_HINT}` },
    ],
  },
  {
    kind: "anthropic",
    provider: true,
    name: "Anthropic",
    description: "Test or judge with Claude models.",
    secret: { label: "API key", required: true },
    fields: [
      { key: "default_model", label: "Default model", placeholder: "claude-opus-5-6" },
      { key: "base_url", label: "Base URL", type: "url", hint: `Only for a gateway. ${URL_HINT}` },
    ],
  },
  {
    kind: "http",
    provider: true,
    name: "Your HTTP endpoint",
    description: "Test your own application: AgentEval posts each case to it and scores the answer.",
    secret: { label: "Bearer token", required: false },
    fields: [{ key: "base_url", label: "Endpoint URL", type: "url", required: true, hint: URL_HINT }],
    note: "Evaluations send real requests. Point this at a test environment if your application can change data.",
  },
  {
    kind: "langfuse",
    provider: false,
    name: "Langfuse",
    description: "Send the trace, output and scores of every finished case to Langfuse.",
    secret: { label: "Secret key", required: true },
    fields: [
      { key: "public_key", label: "Public key", required: true, placeholder: "pk-lf-…" },
      { key: "host", label: "Host", type: "url", placeholder: "https://cloud.langfuse.com" },
    ],
  },
  {
    kind: "deepeval",
    provider: false,
    name: "DeepEval",
    description:
      "Adds answer relevancy, faithfulness and hallucination metrics that run with your judge model.",
    fields: [],
    note: "Needs the optional DeepEval package on the server. Testing the connection checks that it works.",
  },
  {
    kind: "ragas",
    provider: false,
    name: "Ragas",
    description: "Adds Ragas faithfulness, context recall, factual correctness and string similarity.",
    fields: [],
    note: "Needs the optional Ragas package on the server. Testing the connection checks that it works.",
  },
  {
    kind: "promptfoo",
    provider: false,
    name: "Promptfoo",
    description: "Import test cases from a Promptfoo config, and export any dataset as one.",
    fields: [],
    note: "There is nothing to connect. Import and export are on every dataset.",
  },
  {
    kind: "github",
    provider: false,
    name: "GitHub",
    description: "Shows the verdict of pipeline runs as a status on the commit.",
    secret: {
      label: "Access token",
      required: true,
      hint: "A fine-grained token with the Commit statuses permission (read and write).",
    },
    fields: [
      {
        key: "repository",
        label: "Repository",
        placeholder: "owner/name",
        hint: "Statuses go only to this repository. Leave empty for any that the token can access.",
      },
    ],
    note: "Not needed for the release gate itself, which only uses an API key.",
  },
  {
    kind: "mcp",
    provider: false,
    name: "MCP server",
    description: "Discover a server’s tools and copy them into a project, to test how your agent uses them.",
    secret: { label: "Bearer token", required: false },
    fields: [
      {
        key: "url",
        label: "Server URL",
        type: "url",
        required: true,
        placeholder: "https://mcp.example.com/mcp",
        hint: `Streamable HTTP transport. ${URL_HINT}`,
      },
    ],
    note: "Imported tools are simulated during evaluations. AgentEval never runs them on the server.",
  },
];

export const entryOf = (kind: string) => CATALOG.find((entry) => entry.kind === kind);
