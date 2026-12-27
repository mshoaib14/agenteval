"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Loaded, Page } from "@/components/page";
import { SecretOnce } from "@/components/secret-once";
import { Button } from "@/components/ui/button";
import { Confirm, Dialog, DialogActions } from "@/components/ui/dialog";
import { Section, Table, Time } from "@/components/ui/display";
import { Field, FormError, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { InvitationCreated, InvitationOut, MemberOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import { formatDateTime, humanize } from "@/lib/utils";

const ROLES = [
  { value: "owner", hint: "Everything, including deleting the workspace" },
  { value: "admin", hint: "Also members, credentials, API keys and the audit log" },
  { value: "developer", hint: "Also changes projects and datasets, and runs evaluations" },
  { value: "viewer", hint: "Sees everything except credentials and the audit log" },
] as const;

export default function MembersPage() {
  const { can, user } = useSession();
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<InvitationCreated | null>(null);
  const members = useApi<MemberOut[]>("/members");
  const invitations = useApi<InvitationOut[]>(can("admin") ? "/invitations" : null);
  const change = useAction(
    ({ id, role }: { id: string; role: string }) => api.patch(`/members/${id}`, { role }),
    { success: "Role changed." },
  );
  const remove = useAction((id: string) => api.delete(`/members/${id}`), { success: "Member removed." });
  const revoke = useAction((id: string) => api.delete(`/invitations/${id}`), {
    success: "Invitation withdrawn.",
  });
  const close = () => {
    setOpen(false);
    setCreated(null);
  };
  return (
    <Page
      title="Members"
      actions={
        can("admin") && (
          <Button variant="primary" onClick={() => setOpen(true)}>
            Invite someone
          </Button>
        )
      }
    >
      <Loaded query={members}>
        {(data) => (
          <Table>
            <thead>
              <tr>
                <th scope="col">Member</th>
                <th scope="col">Role</th>
                <th scope="col">Joined</th>
                <th scope="col" aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {data.map((member) => {
                // Only an owner can change another owner.
                const editable =
                  can("admin") && member.user.id !== user?.id && (member.role !== "owner" || can("owner"));
                return (
                  <tr key={member.id}>
                    <td>
                      <span className="font-medium">
                        {member.user.name}
                        {member.user.id === user?.id && " (you)"}
                      </span>
                      <span className="block text-xs text-ink-3">{member.user.email}</span>
                    </td>
                    <td>
                      {editable ? (
                        <Select
                          aria-label={`Role of ${member.user.name}`}
                          className="w-36"
                          value={member.role}
                          disabled={change.isPending}
                          onChange={(event) => change.mutate({ id: member.id, role: event.target.value })}
                        >
                          {ROLES.filter(({ value }) => value !== "owner" || can("owner")).map(({ value }) => (
                            <option key={value} value={value}>
                              {humanize(value)}
                            </option>
                          ))}
                        </Select>
                      ) : (
                        humanize(member.role)
                      )}
                    </td>
                    <td className="text-ink-2">
                      <Time iso={member.created_at} />
                    </td>
                    <td className="text-right">
                      {editable && (
                        <Confirm
                          title={`Remove ${member.user.name}?`}
                          description="They lose access to this workspace at once. What they created stays."
                          action="Remove member"
                          onConfirm={() => remove.mutate(member.id)}
                        >
                          <Button size="sm" variant="ghost">
                            Remove
                          </Button>
                        </Confirm>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
        )}
      </Loaded>
      {(invitations.data?.length ?? 0) > 0 && (
        <Section title="Open invitations">
          <Table>
            <thead>
              <tr>
                <th scope="col">Email</th>
                <th scope="col">Role</th>
                <th scope="col">Expires</th>
                <th scope="col" aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {invitations.data?.map((invitation) => (
                <tr key={invitation.id}>
                  <td className="font-medium">{invitation.email}</td>
                  <td>{humanize(invitation.role)}</td>
                  <td className="text-ink-2">{formatDateTime(invitation.expires_at)}</td>
                  <td className="text-right">
                    <Button size="sm" variant="ghost" onClick={() => revoke.mutate(invitation.id)}>
                      Withdraw
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Section>
      )}
      <Section title="What each role can do">
        <dl className="grid gap-x-6 gap-y-2 text-[13px] sm:grid-cols-[120px_1fr]">
          {ROLES.map((role) => (
            <div key={role.value} className="contents">
              <dt className="font-medium">{humanize(role.value)}</dt>
              <dd className="text-ink-2">{role.hint}</dd>
            </div>
          ))}
        </dl>
      </Section>
      <Dialog open={open} onOpenChange={close} title={created ? "Share the invitation" : "Invite someone"}>
        {created ? (
          <SecretOnce value={created.accept_url} onDone={close}>
            AgentEval does not send email. Give this link to {created.email} yourself. It works once, only for
            that address, until {formatDateTime(created.expires_at)}.
          </SecretOnce>
        ) : (
          <InviteForm onCreated={setCreated} />
        )}
      </Dialog>
    </Page>
  );
}

const schema = z.object({
  email: z.email("Enter a valid email address."),
  role: z.enum(["admin", "developer", "viewer"]),
});

function InviteForm({ onCreated }: { onCreated: (invitation: InvitationCreated) => void }) {
  const form = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { email: "", role: "developer" },
  });
  const invite = useAction(
    (body: z.infer<typeof schema>) => api.post<InvitationCreated>("/invitations", body),
    {
      onSuccess: onCreated,
      quiet: true,
    },
  );
  return (
    <form className="space-y-4" noValidate onSubmit={form.handleSubmit((values) => invite.mutate(values))}>
      <Field label="Email" error={form.formState.errors.email?.message}>
        <Input type="email" {...form.register("email")} />
      </Field>
      <Field label="Role">
        <Select {...form.register("role")}>
          <option value="admin">Admin</option>
          <option value="developer">Developer</option>
          <option value="viewer">Viewer</option>
        </Select>
      </Field>
      <FormError>{invite.error?.message}</FormError>
      <DialogActions>
        <Button type="submit" variant="primary" pending={invite.isPending}>
          Create invitation
        </Button>
      </DialogActions>
    </form>
  );
}
