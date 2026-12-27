"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { SessionOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { useSession } from "@/lib/session";

const schema = z.object({
  name: z.string().trim().min(1, "Enter your name."),
  email: z.email("Enter a valid email address."),
  password: z.string().min(12, "Use at least 12 characters."),
});

interface Props {
  invitation?: { token: string; email: string };
  onRegistered?: () => void;
}

export function RegisterForm({ invitation, onRegistered }: Props) {
  const { signIn } = useSession();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { name: "", email: invitation?.email ?? "", password: "" },
  });
  const register = useAction(
    (body: z.infer<typeof schema>) =>
      api.post<SessionOut>("/auth/register", { ...body, invitation_token: invitation?.token }),
    {
      onSuccess: (session) => {
        signIn(session);
        onRegistered?.();
      },
      quiet: true,
    },
  );
  const fields = register.error?.fields ?? {};
  return (
    <form className="space-y-4" noValidate onSubmit={form.handleSubmit((values) => register.mutate(values))}>
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input autoComplete="name" autoFocus {...form.register("name")} />
      </Field>
      <Field label="Work email" error={form.formState.errors.email?.message ?? fields.email}>
        <Input type="email" autoComplete="email" readOnly={Boolean(invitation)} {...form.register("email")} />
      </Field>
      <Field
        label="Password"
        hint="At least 12 characters. A few unrelated words work well."
        error={form.formState.errors.password?.message ?? fields.password}
      >
        <Input type="password" autoComplete="new-password" {...form.register("password")} />
      </Field>
      <FormError>{Object.keys(fields).length === 0 ? register.error?.message : null}</FormError>
      <Button type="submit" variant="primary" className="w-full" pending={register.isPending}>
        Create account
      </Button>
    </form>
  );
}
