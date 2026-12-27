"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog, DialogActions } from "@/components/ui/dialog";
import { DefinitionList, Section } from "@/components/ui/display";
import { Field, FormError, Input } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { OrganizationOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import { formatDateTime } from "@/lib/utils";

export default function OrganizationPage() {
  const router = useRouter();
  const { can, current, addMembership, reload } = useSession();
  const [deleting, setDeleting] = useState(false);
  const organization = current?.organization;
  const form = useForm({ defaultValues: { name: organization?.name ?? "" } });
  const save = useAction((body: { name: string }) => api.patch<OrganizationOut>("/organization", body), {
    success: "Name saved.",
    quiet: true,
    onSuccess: (saved) => current && addMembership({ ...current, organization: saved }),
  });
  const reset = useAction(() => api.post("/organization/demo/reset"), {
    success: "The demo data is back to its original state.",
    onSuccess: () => {
      router.push("/dashboard");
      void reload();
    },
  });
  if (!organization) return null;
  return (
    <Page
      title="Organization"
      actions={
        <>
          <Button asChild>
            <Link href="/settings/billing">Usage and billing</Link>
          </Button>
          {can("admin") && (
            <Button asChild>
              <Link href="/settings/audit">Audit log</Link>
            </Button>
          )}
        </>
      }
    >
      <form className="max-w-md space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
        <Field label="Workspace name" error={form.formState.errors.name?.message}>
          <Input
            disabled={!can("admin")}
            maxLength={120}
            {...form.register("name", { required: "Enter a name." })}
          />
        </Field>
        <FormError>{save.error?.message}</FormError>
        {can("admin") && (
          <Button type="submit" variant="primary" pending={save.isPending}>
            Save name
          </Button>
        )}
      </form>
      <Section title="Details">
        <DefinitionList
          items={[
            ["Workspace id", <code key="id">{organization.id}</code>],
            ["Created", formatDateTime(organization.created_at)],
          ]}
        />
      </Section>
      {organization.is_demo && can("developer") && (
        <Section
          title="Demo data"
          description="Removes everything you changed here and restores the samples."
        >
          <Confirm
            title="Reset the demo workspace?"
            description="Your changes in this workspace are lost, for everyone who is using it."
            action="Reset demo data"
            onConfirm={() => reset.mutate()}
          >
            <Button pending={reset.isPending}>Reset demo data</Button>
          </Confirm>
        </Section>
      )}
      {can("owner") && !organization.is_demo && (
        <Section
          title="Delete workspace"
          description="Deletes every project, dataset, result, key and credential for good."
        >
          <Button onClick={() => setDeleting(true)}>Delete workspace</Button>
          <Dialog open={deleting} onOpenChange={setDeleting} title={`Delete ${organization.name}?`}>
            <DeleteForm organization={organization} />
          </Dialog>
        </Section>
      )}
    </Page>
  );
}

function DeleteForm({ organization }: { organization: OrganizationOut }) {
  const router = useRouter();
  const { reload } = useSession();
  const [text, setText] = useState("");
  const remove = useAction(() => api.delete("/organization", { confirm: text }), {
    quiet: true,
    success: "Workspace deleted.",
    onSuccess: () => {
      router.push("/dashboard");
      void reload();
    },
  });
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        remove.mutate();
      }}
    >
      <p>This cannot be undone.</p>
      <Field label={`Type “${organization.name}” to confirm`}>
        <Input autoComplete="off" value={text} onChange={(event) => setText(event.target.value)} />
      </Field>
      <FormError>{remove.error?.message}</FormError>
      <DialogActions>
        <Button
          type="submit"
          variant="danger"
          disabled={text !== organization.name}
          pending={remove.isPending}
        >
          Delete workspace
        </Button>
      </DialogActions>
    </form>
  );
}
