"use client";

import { StatRow, StatTile } from "@/components/charts";
import { Loaded, Page } from "@/components/page";
import { DefinitionList, Notice, Section } from "@/components/ui/display";
import type { UsageOut } from "@/lib/api/types";
import { useApi } from "@/lib/hooks";
import { formatCompact, formatCost, formatNumber, humanize } from "@/lib/utils";

export default function BillingPage() {
  const usage = useApi<UsageOut>("/organization/usage");
  return (
    <Page
      title="Usage and billing"
      breadcrumbs={[{ label: "Organization", href: "/settings/organization" }]}
      description="What this workspace used this month. Sample runs of the demo do not count."
    >
      <Loaded query={usage}>
        {(data) => (
          <>
            <StatRow>
              <StatTile
                label="Evaluated cases"
                value={formatNumber(data.cases_this_month)}
                note={
                  data.monthly_case_quota
                    ? `of ${formatNumber(data.monthly_case_quota)} per month`
                    : "No monthly limit"
                }
              />
              <StatTile label="Runs" value={formatNumber(data.runs_this_month)} />
              <StatTile label="Tokens" value={formatCompact(data.tokens_this_month)} />
              <StatTile label="Estimated provider cost" value={formatCost(data.estimated_cost_this_month)} />
            </StatRow>
            <Section title="Plan">
              <DefinitionList
                items={[
                  ["Plan", humanize(data.plan)],
                  ["Members", formatNumber(data.members)],
                  ["Projects", formatNumber(data.projects)],
                ]}
              />
              <Notice>
                Payments are not set up in this installation. AgentEval counts usage and enforces a
                workspace’s monthly case limit, so an operator can connect a payment provider. Your AI
                provider bills you directly.
              </Notice>
            </Section>
          </>
        )}
      </Loaded>
    </Page>
  );
}
