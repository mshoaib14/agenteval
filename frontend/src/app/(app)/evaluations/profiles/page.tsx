"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import { FilterBar, ProjectFilter, useProjects } from "@/components/filters";
import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Confirm } from "@/components/ui/dialog";
import { EmptyState, Pagination, RowLink, Table, Time } from "@/components/ui/display";
import { api } from "@/lib/api/client";
import type { Page as PageOf, ProfileOut, RunDetail } from "@/lib/api/types";
import { useAction, useApi, useUrlState } from "@/lib/hooks";
import { PAGE_SIZE } from "@/lib/options";
import { useSession } from "@/lib/session";
import { humanize } from "@/lib/utils";

const DEFAULTS = { project: "" };

export default function ProfilesPage() {
  const router = useRouter();
  const { can } = useSession();
  const [state, set] = useUrlState(DEFAULTS);
  const projects = useProjects();
  const profiles = useApi<PageOf<ProfileOut>>("/profiles", {
    project_id: state.project,
    limit: PAGE_SIZE,
    offset: (state.page - 1) * PAGE_SIZE,
  });
  const run = useAction((id: string) => api.post<RunDetail>("/runs", { profile_id: id }), {
    onSuccess: (created) => router.push(`/evaluations/${created.id}`),
  });
  const remove = useAction((id: string) => api.delete(`/profiles/${id}`), { success: "Profile deleted." });
  const names = new Map(projects.data?.items.map((item) => [item.id, item.name]));
  return (
    <Page
      title="Profiles"
      breadcrumbs={[{ label: "Evaluations", href: "/evaluations" }]}
      description="Saved evaluation setups. Your CI pipeline refers to one by name."
      actions={
        can("developer") && (
          <Button asChild variant="primary">
            <Link href="/evaluations/new">New profile</Link>
          </Button>
        )
      }
    >
      <FilterBar>
        <ProjectFilter value={state.project} onChange={(project) => set({ project })} />
      </FilterBar>
      <Loaded query={profiles}>
        {(data) =>
          data.total === 0 ? (
            <EmptyState title="No profiles yet">
              Set up an evaluation once and run it again with one click.
            </EmptyState>
          ) : (
            <div className="space-y-3">
              <Table>
                <thead>
                  <tr>
                    <th scope="col">Profile</th>
                    <th scope="col">Project</th>
                    <th scope="col">Environment</th>
                    <th scope="col">Metrics</th>
                    <th scope="col">Gates</th>
                    <th scope="col">Updated</th>
                    <th scope="col" aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((profile) => (
                    <tr key={profile.id}>
                      <td className="max-w-80">
                        <RowLink href={`/evaluations/new?profile=${profile.id}`} className="block truncate">
                          {profile.name}
                        </RowLink>
                        <span className="block truncate text-xs text-ink-3">{profile.description}</span>
                      </td>
                      <td>{names.get(profile.project_id)}</td>
                      <td>{humanize(profile.environment)}</td>
                      <td>{profile.settings.metrics.length}</td>
                      <td>{profile.settings.gates?.length ?? 0}</td>
                      <td className="text-ink-2">
                        <Time iso={profile.updated_at} />
                      </td>
                      <td>
                        {can("developer") && (
                          <span className="flex justify-end gap-1.5">
                            <Confirm
                              title={`Delete ${profile.name}?`}
                              description="Its runs are kept. A pipeline that uses this profile will fail until you change it."
                              action="Delete profile"
                              onConfirm={() => remove.mutate(profile.id)}
                            >
                              <Button size="sm" variant="ghost">
                                Delete
                              </Button>
                            </Confirm>
                            <Button
                              size="sm"
                              aria-label={`Run ${profile.name}`}
                              disabled={run.isPending}
                              onClick={() => run.mutate(profile.id)}
                            >
                              Run
                            </Button>
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <Pagination
                total={data.total}
                limit={PAGE_SIZE}
                page={state.page}
                onPage={(page) => set({ page: String(page) })}
              />
            </div>
          )
        }
      </Loaded>
    </Page>
  );
}
