"use client";

import { useState } from "react";

import { api } from "@/lib/api/client";
import type { FindingOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { useSession } from "@/lib/session";

import { SeverityBadge, StatusBadge } from "./status";
import { Dialog } from "./ui/dialog";
import { Payload, Section, Table, TextLink, Time } from "./ui/display";
import { Field, Select } from "./ui/form";

export function FindingTable({ findings }: { findings: FindingOut[] }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const open = findings.find((item) => item.id === openId);
  return (
    <>
      <Table>
        <thead>
          <tr>
            <th scope="col">Finding</th>
            <th scope="col">Severity</th>
            <th scope="col">Evidence</th>
            <th scope="col">Status</th>
            <th scope="col">Found</th>
          </tr>
        </thead>
        <tbody>
          {findings.map((finding) => (
            <tr key={finding.id}>
              <td>
                <button
                  type="button"
                  className="text-left font-medium hover:underline"
                  onClick={() => setOpenId(finding.id)}
                >
                  {finding.title}
                </button>
              </td>
              <td>
                <SeverityBadge severity={finding.severity} />
              </td>
              <td className="max-w-md truncate text-ink-2">{finding.evidence}</td>
              <td>
                <StatusBadge status={finding.status} />
              </td>
              <td className="text-ink-2">
                <Time iso={finding.created_at} />
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
      <Dialog wide open={open !== undefined} onOpenChange={() => setOpenId(null)} title={open?.title ?? ""}>
        {open && <Finding finding={open} />}
      </Dialog>
    </>
  );
}

function Finding({ finding }: { finding: FindingOut }) {
  const { can } = useSession();
  const update = useAction((status: string) => api.patch(`/security/findings/${finding.id}`, { status }), {
    success: "Finding updated.",
  });
  return (
    <div className="space-y-5">
      <SeverityBadge severity={finding.severity} />
      <Section title="Evidence">
        <Payload>{finding.evidence}</Payload>
        {finding.result_id && (
          <TextLink href={`/evaluations/${finding.run_id}/cases/${finding.result_id}`}>
            See the attack and the full answer
          </TextLink>
        )}
      </Section>
      <Section title="How to fix it">
        <p>{finding.remediation}</p>
      </Section>
      <Field label="Status">
        <Select
          value={finding.status}
          disabled={!can("developer") || update.isPending}
          onChange={(event) => update.mutate(event.target.value)}
        >
          <option value="open">Open</option>
          <option value="accepted_risk">Accepted risk</option>
          <option value="resolved">Resolved</option>
        </Select>
      </Field>
    </div>
  );
}
