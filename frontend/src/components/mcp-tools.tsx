"use client";

import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import { api } from "@/lib/api/client";
import type { IntegrationOut, VersionOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { parseJson, toJson } from "@/lib/parse";
import { useSession } from "@/lib/session";
import { plural } from "@/lib/utils";

import { useProjects } from "./filters";
import { CodeEditor } from "./json-editor";
import { Button } from "./ui/button";
import { Badge, EmptyState, Notice, Payload, Section, Table } from "./ui/display";
import { Checkbox, Field, FormError, Input, Select, Switch } from "./ui/form";

interface Tool {
  name: string;
  description: string;
  parameters: { properties?: Record<string, unknown> };
  read_only: boolean;
  destructive: boolean;
}

interface McpConfig {
  url: string;
  allowed_tools: string[];
  is_test_environment: boolean;
}

/** Tool metadata from the last sync. Everything here came from the server, so it is shown as plain text. */
export function McpTools({ integration }: { integration: IntegrationOut }) {
  const { can } = useSession();
  const tools = (integration.discovered.tools ?? []) as Tool[];
  const [selected, setSelected] = useState<string[]>([]);
  if (tools.length === 0)
    return <EmptyState title="No tools yet">Test the connection to read the server’s tool list.</EmptyState>;
  return (
    <div className="space-y-6">
      <Section title={plural(tools.length, "tool")}>
        <Table>
          <thead>
            <tr>
              <th scope="col" aria-label="Select" className="w-8" />
              <th scope="col">Tool</th>
              <th scope="col">Server says</th>
            </tr>
          </thead>
          <tbody>
            {tools.map((tool) => (
              <tr key={tool.name}>
                <td>
                  <Checkbox
                    aria-label={`Select ${tool.name}`}
                    checked={selected.includes(tool.name)}
                    onCheckedChange={(checked) =>
                      setSelected((old) =>
                        checked ? [...old, tool.name] : old.filter((name) => name !== tool.name),
                      )
                    }
                  />
                </td>
                <td>
                  <span className="font-mono text-[12.5px] font-medium">{tool.name}</span>
                  <span className="block text-ink-2">{tool.description}</span>
                </td>
                <td>
                  <Badge tone={tool.read_only ? "neutral" : "warn"}>
                    {tool.read_only ? "Read only" : "Can change data"}
                  </Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </Table>
      </Section>
      {can("developer") && <ImportTools integration={integration} selected={selected} />}
      {can("admin") && <TestCall integration={integration} tools={tools} />}
    </div>
  );
}

function ImportTools({ integration, selected }: { integration: IntegrationOut; selected: string[] }) {
  const projects = useProjects();
  const form = useForm({ defaultValues: { project_id: "", base_version_id: "", version_label: "" } });
  const projectId = useWatch({ control: form.control, name: "project_id" });
  const versions = useApi<VersionOut[]>(projectId ? `/projects/${projectId}/versions` : null);
  const add = useAction(
    (values: { project_id: string; base_version_id: string; version_label: string }) =>
      api.post<VersionOut>(`/integrations/${integration.id}/mcp/import`, {
        ...values,
        base_version_id: values.base_version_id || null,
        tools: selected,
      }),
    { success: (version) => `Created version ${version.label} with the tools.`, quiet: true },
  );
  return (
    <Section
      title="Add the selected tools to a project"
      description="Creates a new version whose agent can call them. During evaluations they return simulated results."
    >
      <form className="space-y-3" onSubmit={form.handleSubmit((values) => add.mutate(values))}>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Project">
            <Select {...form.register("project_id", { required: true })}>
              <option value="">Choose a project</option>
              {projects.data?.items.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Based on">
            <Select {...form.register("base_version_id")}>
              <option value="">An empty version</option>
              {versions.data?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="New version label">
            <Input {...form.register("version_label", { required: true })} />
          </Field>
        </div>
        <FormError>{add.error?.message}</FormError>
        <Button type="submit" disabled={selected.length === 0} pending={add.isPending}>
          Add {plural(selected.length, "tool")}
        </Button>
      </form>
    </Section>
  );
}

function TestCall({ integration, tools }: { integration: IntegrationOut; tools: Tool[] }) {
  const config = integration.config as unknown as McpConfig;
  const readable = tools.filter((tool) => tool.read_only);
  const [name, setName] = useState("");
  const [args, setArgs] = useState("{}");
  const [problem, setProblem] = useState<string | null>(null);
  const save = useAction((change: Partial<McpConfig>) =>
    api.patch(`/integrations/${integration.id}`, { config: { ...config, ...change } }),
  );
  const call = useAction(
    (input: Record<string, unknown>) =>
      api.post<Record<string, unknown>>(`/integrations/${integration.id}/mcp/call`, {
        tool: name,
        arguments: input,
      }),
    { quiet: true },
  );
  return (
    <Section
      title="Try a tool on the server"
      description="Runs the real tool once, only when you ask. It must be read only, approved below, and the server must be a test environment. Every call is in the audit log."
    >
      <label className="flex items-center gap-3 text-[13px]">
        <Switch
          checked={config.is_test_environment}
          disabled={save.isPending}
          onCheckedChange={(value) => save.mutate({ is_test_environment: value })}
        />
        This server is a test environment
      </label>
      {config.is_test_environment && readable.length === 0 && (
        <Notice>The server marks none of its tools as read only, so none can be tried here.</Notice>
      )}
      {config.is_test_environment && readable.length > 0 && (
        <div className="space-y-4">
          <fieldset>
            <legend className="mb-2 text-[13px] font-medium">Approved tools</legend>
            <ul className="flex flex-wrap gap-x-5 gap-y-2">
              {readable.map((tool) => (
                <li key={tool.name}>
                  <label className="flex items-center gap-2 font-mono text-[12.5px]">
                    <Checkbox
                      disabled={save.isPending}
                      checked={config.allowed_tools.includes(tool.name)}
                      onCheckedChange={(checked) =>
                        save.mutate({
                          allowed_tools: checked
                            ? [...config.allowed_tools, tool.name]
                            : config.allowed_tools.filter((item) => item !== tool.name),
                        })
                      }
                    />
                    {tool.name}
                  </label>
                </li>
              ))}
            </ul>
          </fieldset>
          <Field label="Tool">
            <Select value={name} onChange={(event) => setName(event.target.value)}>
              <option value="">Choose an approved tool</option>
              {config.allowed_tools.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </Select>
          </Field>
          <CodeEditor value={args} onChange={setArgs} label="Arguments as JSON" height={100} />
          <FormError>{problem ?? call.error?.message}</FormError>
          <Button
            disabled={!name}
            pending={call.isPending}
            onClick={() => {
              const parsed = parseJson<Record<string, unknown>>(args, "object");
              setProblem(parsed.ok ? null : parsed.error);
              if (parsed.ok) call.mutate(parsed.value);
            }}
          >
            Run {name || "tool"}
          </Button>
          {call.data && <Payload>{toJson(call.data)}</Payload>}
        </div>
      )}
    </Section>
  );
}
