"use client";

import { useParams, useRouter } from "next/navigation";
import { type DragEvent, useState } from "react";

import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { CodeBlock, Notice, Section, Table } from "@/components/ui/display";
import { FormError } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { DatasetOut, ImportReport } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { cn, plural } from "@/lib/utils";

const EXAMPLE = `{"input": "Can I return a lamp after 20 days?", "reference_answer": "Yes, within 30 days of delivery.", "tags": ["returns"]}
{"input": "Refund order A-1042", "expected_tool_calls": [{"name": "create_refund", "arguments": {"order_id": "A-1042"}}]}`;

export default function ImportPage() {
  const { id } = useParams<{ id: string }>();
  const dataset = useApi<DatasetOut>(`/datasets/${id}`);
  return <Loaded query={dataset}>{(data) => <Import dataset={data} />}</Loaded>;
}

function Import({ dataset }: { dataset: DatasetOut }) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);

  const send = (upload: File, params: { dry_run?: boolean; skip_invalid?: boolean }) => {
    const body = new FormData();
    body.append("file", upload);
    return api.post<ImportReport>(`/datasets/${dataset.id}/import`, body, params);
  };
  const check = useAction((upload: File) => send(upload, { dry_run: true }), { quiet: true });
  const save = useAction((upload: File) => send(upload, { skip_invalid: true }), {
    success: (report) => `Imported ${plural(report.imported, "case")}.`,
    onSuccess: () => router.push(`/datasets/${dataset.id}`),
  });
  const choose = (upload: File | undefined) => {
    if (!upload) return;
    setFile(upload);
    check.mutate(upload);
  };
  const report = check.data;

  return (
    <Page
      title="Import cases"
      breadcrumbs={[
        { label: "Datasets", href: "/datasets" },
        { label: dataset.name, href: `/datasets/${dataset.id}` },
      ]}
      description="The file is checked first. Nothing is saved until you confirm."
    >
      <label
        onDragOver={(event: DragEvent) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event: DragEvent) => {
          event.preventDefault();
          setDragging(false);
          choose(event.dataTransfer.files[0]);
        }}
        className={cn(
          "block cursor-pointer rounded-lg border border-dashed border-line-strong px-6 py-10 text-center focus-within:border-accent hover:bg-panel",
          dragging && "border-accent bg-accent-soft",
        )}
      >
        <input
          type="file"
          accept=".json,.jsonl,.yaml,.yml"
          className="sr-only"
          onChange={(event) => {
            choose(event.target.files?.[0]);
            // Choosing the same file again after fixing it must trigger a new check.
            event.target.value = "";
          }}
        />
        <span className="font-medium">{file ? file.name : "Choose a file or drop it here"}</span>
        <span className="mt-1 block text-[13px] text-ink-2">
          JSON, JSONL or a Promptfoo YAML config, up to 10 MB and 10,000 cases
        </span>
      </label>
      {check.isPending && <p role="status">Checking {file?.name}</p>}
      <FormError>{check.error?.message}</FormError>

      {report && file && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p>
              <strong>{plural(report.valid, "case")}</strong> ready to import
              {report.issues.length > 0 && `, ${plural(report.issues.length, "problem")} found`}.
            </p>
            <Button
              variant="primary"
              disabled={report.valid === 0}
              pending={save.isPending}
              onClick={() => save.mutate(file)}
            >
              Import {plural(report.valid, report.issues.length ? "valid case" : "case")}
            </Button>
          </div>
          {report.issues.length > 0 && (
            <Section
              title="Problems"
              description="Fix the file and choose it again, or import the valid cases and leave these out."
            >
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Where</th>
                    <th scope="col">Problem</th>
                  </tr>
                </thead>
                <tbody>
                  {report.issues.map((issue, index) => (
                    <tr key={index}>
                      <td className="whitespace-nowrap">{issue.location}</td>
                      <td>{issue.message}</td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </Section>
          )}
          {(report.warnings?.length ?? 0) > 0 && (
            <Notice tone="warn">
              <ul className="space-y-1">
                {report.warnings?.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </Notice>
          )}
          {report.preview.length > 0 && (
            <Section title="Preview">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Input</th>
                    <th scope="col">Expected</th>
                  </tr>
                </thead>
                <tbody>
                  {report.preview.map((item, index) => (
                    <tr key={index}>
                      <td className="max-w-md truncate">{item.input}</td>
                      <td className="max-w-md truncate text-ink-2">
                        {item.reference_answer ?? item.expected_output ?? ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            </Section>
          )}
        </div>
      )}
      {!report && (
        <Section
          title="File format"
          description="One JSON object per line, or a JSON array of the same objects. Only input is required. Common names such as question, answer and contexts are understood too."
        >
          <CodeBlock title="cases.jsonl" code={EXAMPLE} />
        </Section>
      )}
    </Page>
  );
}
