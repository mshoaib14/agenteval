"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";

import { Loaded } from "@/components/page";
import { RegisterForm } from "@/components/register-form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { InvitationPreview, MembershipOut } from "@/lib/api/types";
import { useAction, useApi, useTitle } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import { humanize } from "@/lib/utils";

export default function InvitePage() {
  useTitle("Join a workspace");
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const { status, user, addMembership, signOut } = useSession();
  const invitation = useApi<InvitationPreview>(
    `/auth/invitations/${encodeURIComponent(token)}`,
    {},
    { retry: false },
  );
  const accept = useAction(
    () => api.post<MembershipOut>(`/auth/invitations/${encodeURIComponent(token)}/accept`),
    {
      success: "You joined the workspace.",
      onSuccess: (membership) => {
        addMembership(membership);
        router.replace("/dashboard");
      },
    },
  );

  return (
    <Loaded query={invitation}>
      {(data) => (
        <div className="space-y-6">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Join {data.organization_name}</h1>
            <p className="mt-1 text-ink-2">
              {data.email} is invited as {humanize(data.role).toLowerCase()}.
            </p>
          </div>
          {status === "signed-in" && user?.email === data.email && (
            <Button
              variant="primary"
              className="w-full"
              pending={accept.isPending}
              onClick={() => accept.mutate()}
            >
              Join workspace
            </Button>
          )}
          {status === "signed-in" && user?.email !== data.email && (
            <div className="space-y-3">
              <p>You are signed in as {user?.email}. Sign out to join with the invited address.</p>
              <Button onClick={() => void signOut()}>Sign out</Button>
            </div>
          )}
          {status === "signed-out" && (
            <>
              {/* Registering with the token also accepts the invitation. */}
              <RegisterForm
                invitation={{ token, email: data.email }}
                onRegistered={() => router.replace("/dashboard")}
              />
              <p className="text-ink-2">
                Already have an account?{" "}
                <Link
                  href={`/login?next=${encodeURIComponent(`/invite/${token}`)}`}
                  className="text-accent hover:underline"
                >
                  Sign in to join
                </Link>
              </p>
            </>
          )}
        </div>
      )}
    </Loaded>
  );
}
