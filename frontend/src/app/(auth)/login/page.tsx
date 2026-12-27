"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { SessionOut } from "@/lib/api/types";
import { useAction, useApi, useTitle } from "@/lib/hooks";
import { safeNext } from "@/lib/navigation";
import { useSession } from "@/lib/session";

const schema = z.object({
  email: z.email("Enter a valid email address."),
  password: z.string().min(1, "Enter your password."),
});

export default function LoginPage() {
  useTitle("Sign in");
  const router = useRouter();
  const search = useSearchParams();
  const { signIn, status, current } = useSession();
  const config = useApi<{ demo_mode: boolean; registration_enabled: boolean }>("/config");
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });

  useEffect(() => {
    const next = search.get("next");
    if (status === "signed-in") router.replace(next || current ? safeNext(next) : "/onboarding");
  }, [status, current, router, search]);

  const login = useAction((body: z.infer<typeof schema>) => api.post<SessionOut>("/auth/login", body), {
    onSuccess: signIn,
    quiet: true,
  });
  const demo = useAction(() => api.post<SessionOut>("/auth/demo"), { onSuccess: signIn });

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Sign in</h1>
      <form className="space-y-4" noValidate onSubmit={form.handleSubmit((values) => login.mutate(values))}>
        <Field label="Email" error={form.formState.errors.email?.message}>
          <Input type="email" autoComplete="email" autoFocus {...form.register("email")} />
        </Field>
        <Field label="Password" error={form.formState.errors.password?.message}>
          <Input type="password" autoComplete="current-password" {...form.register("password")} />
        </Field>
        <FormError>{login.error?.message}</FormError>
        <Button type="submit" variant="primary" className="w-full" pending={login.isPending}>
          Sign in
        </Button>
      </form>
      {config.data?.demo_mode && (
        <div className="border-t border-line-strong pt-5">
          <p className="mb-3 text-ink-2">
            Have a look around first. The demo workspace has sample projects and results.
          </p>
          <Button className="w-full" pending={demo.isPending} onClick={() => demo.mutate()}>
            Open the demo
          </Button>
        </div>
      )}
      {config.data?.registration_enabled && (
        <p className="text-ink-2">
          New here?{" "}
          <Link href="/register" className="text-accent hover:underline">
            Create an account
          </Link>
        </p>
      )}
    </div>
  );
}
