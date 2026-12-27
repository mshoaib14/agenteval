"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Loaded, Page } from "@/components/page";
import { ProfileBuilder, ProfileSummary } from "@/components/profile-builder";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { DatasetOut, ProfileOut, RunDetail } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { applyRecommended, type Draft, emptyDraft, firstProblem, toBody, toDraft } from "@/lib/profile";
import { useSession } from "@/lib/session";

export default function NewEvaluationPage() {
  const search = useSearchParams();
  const profileId = search.get("profile");
  const datasetId = search.get("dataset");
  const profile = useApi<ProfileOut>(profileId && `/profiles/${profileId}`);
  const dataset = useApi<DatasetOut>(datasetId && `/datasets/${datasetId}`);

  if (profileId)
    return (
      <Loaded query={profile}>
        {(data) => <Builder key={data.id} profile={data} initial={toDraft(data)} />}
      </Loaded>
    );
  if (datasetId)
    return (
      <Loaded query={dataset}>
        {(data) => (
          <Builder
            key={data.id}
            initial={{
              ...applyRecommended(emptyDraft(search.get("project") ?? data.project_id ?? "", data.id), data),
              name: `${data.name} check`,
            }}
          />
        )}
      </Loaded>
    );
  return <Builder initial={emptyDraft(search.get("project") ?? "")} />;
}

function Builder({ initial, profile }: { initial: Draft; profile?: ProfileOut }) {
  const router = useRouter();
  const { can } = useSession();
  const [draft, setDraft] = useState(initial);
  // The saved profile, which a second attempt after an error must update instead of creating again.
  const [saved, setSaved] = useState<{ id: string; draft: Draft } | null>(
    profile ? { id: profile.id, draft: initial } : null,
  );
  const dataset = useApi<DatasetOut>(draft.dataset_id ? `/datasets/${draft.dataset_id}` : null);
  const changed = saved === null || JSON.stringify(saved.draft) !== JSON.stringify(draft);
  const problem = firstProblem(draft);

  const save = async () => {
    if (saved && !changed) return saved.id;
    const body = toBody(draft);
    const { id } = saved
      ? await api.put<ProfileOut>(`/profiles/${saved.id}`, body)
      : await api.post<ProfileOut>("/profiles", body);
    setSaved({ id, draft });
    return id;
  };
  const saveOnly = useAction(save, { success: "Profile saved.", quiet: true });
  const start = useAction(async () => api.post<RunDetail>("/runs", { profile_id: await save() }), {
    quiet: true,
    onSuccess: (run) => router.push(`/evaluations/${run.id}`),
  });
  const error = start.error ?? saveOnly.error;
  const editable = can("developer");

  return (
    <Page
      title={profile ? profile.name : "New evaluation"}
      breadcrumbs={[
        { label: "Evaluations", href: "/evaluations" },
        ...(profile ? [{ label: "Profiles", href: "/evaluations/profiles" }] : []),
      ]}
      description={
        profile ? "Run this profile, or change it first." : "Choose what to test and how to score it."
      }
    >
      <fieldset disabled={!editable} className="min-w-0">
        <ProfileBuilder draft={draft} update={setDraft} />
      </fieldset>
      {editable && (
        <div className="sticky bottom-0 -mx-4 space-y-3 border-t border-line bg-canvas px-4 py-4 sm:-mx-8 sm:px-8">
          <FormError>{error?.message}</FormError>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <ProfileSummary draft={draft} cases={dataset.data?.case_count} />
            <div className="flex items-center gap-3">
              {problem && <span className="text-[13px] text-ink-2">{problem}</span>}
              <Button
                disabled={problem !== null || !changed}
                pending={saveOnly.isPending}
                onClick={() => saveOnly.mutate()}
              >
                Save profile
              </Button>
              <Button
                variant="primary"
                disabled={problem !== null}
                pending={start.isPending}
                onClick={() => start.mutate()}
              >
                {changed ? "Save and run" : "Run evaluation"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </Page>
  );
}
