"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTheme } from "next-themes";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Section } from "@/components/ui/display";
import { Field, FormError, Input, Select } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { UserOut } from "@/lib/api/types";
import { useAction } from "@/lib/hooks";
import { useSession } from "@/lib/session";

export default function PreferencesPage() {
  const { user } = useSession();
  const { theme, setTheme } = useTheme();
  return (
    <Page title="Preferences" description="Your own profile. It applies to every workspace you are in.">
      <div className="max-w-md space-y-8">
        <ProfileForm />
        <Section title="Appearance">
          <Field label="Theme">
            <Select value={theme} onChange={(event) => setTheme(event.target.value)}>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
              <option value="system">Same as this device</option>
            </Select>
          </Field>
        </Section>
        {!user?.is_demo && <PasswordForm />}
      </div>
    </Page>
  );
}

function ProfileForm() {
  const { user, updateUser } = useSession();
  const form = useForm({ defaultValues: { name: user?.name ?? "" } });
  const save = useAction((body: { name: string }) => api.patch<UserOut>("/auth/me", body), {
    success: "Name saved.",
    onSuccess: updateUser,
    quiet: true,
  });
  return (
    <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
      <Field label="Email" hint="The address you sign in with. It cannot be changed.">
        <Input value={user?.email ?? ""} readOnly className="text-ink-2" />
      </Field>
      <Field label="Name" error={form.formState.errors.name?.message}>
        <Input
          autoComplete="name"
          maxLength={120}
          disabled={user?.is_demo}
          {...form.register("name", { required: "Enter your name." })}
        />
      </Field>
      <FormError>{save.error?.message}</FormError>
      {!user?.is_demo && (
        <Button type="submit" variant="primary" pending={save.isPending}>
          Save name
        </Button>
      )}
    </form>
  );
}

const schema = z.object({
  current_password: z.string().min(1, "Enter your current password."),
  new_password: z.string().min(10, "Use at least 10 characters.").max(200),
});

function PasswordForm() {
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { current_password: "", new_password: "" },
  });
  const save = useAction((body: z.infer<typeof schema>) => api.post("/auth/password", body), {
    success: "Password changed. Your other sessions were signed out.",
    onSuccess: () => form.reset(),
    quiet: true,
  });
  const { errors } = form.formState;
  return (
    <Section title="Password">
      <form className="space-y-4" onSubmit={form.handleSubmit((values) => save.mutate(values))}>
        <Field label="Current password" error={errors.current_password?.message}>
          <Input type="password" autoComplete="current-password" {...form.register("current_password")} />
        </Field>
        <Field label="New password" hint="At least 10 characters." error={errors.new_password?.message}>
          <Input type="password" autoComplete="new-password" {...form.register("new_password")} />
        </Field>
        <FormError>{save.error?.message}</FormError>
        <Button type="submit" pending={save.isPending}>
          Change password
        </Button>
      </form>
    </Section>
  );
}
