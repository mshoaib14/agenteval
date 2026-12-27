"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { Loaded, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { EmptyState, Notice, Panel, Section } from "@/components/ui/display";
import { Field, FormError, Input, Select, Textarea } from "@/components/ui/form";
import { api } from "@/lib/api/client";
import type { ExperimentOut, Page as PageOf, ProfileOut, ProviderOut, VersionOut } from "@/lib/api/types";
import { useAction, useApi } from "@/lib/hooks";
import { REFERENCE_MODELS } from "@/lib/options";

const variant = z.object({
  label: z.string().trim().min(1, "Name this variant.").max(80),
  project_version_id: z.string(),
  provider_config_id: z.string(),
  model: z.string(),
});

const schema = z
  .object({
    name: z.string().trim().min(1, "Name the experiment.").max(160),
    hypothesis: z.string().max(2000),
    profile_id: z.string().min(1, "Choose a profile."),
    variants: z.array(variant).min(2).max(6),
  })
  .superRefine(({ variants }, context) => {
    variants.forEach((item, index) => {
      if (variants.findIndex((other) => other.label === item.label) !== index)
        context.addIssue({
          code: "custom",
          path: ["variants", index, "label"],
          message: "Use a different name.",
        });
    });
  });

type Values = z.infer<typeof schema>;
const blank = { project_version_id: "", provider_config_id: "", model: "" };

export default function NewExperimentPage() {
  const profiles = useApi<PageOf<ProfileOut>>("/profiles", { limit: 200 });
  return (
    <Page
      title="New experiment"
      breadcrumbs={[{ label: "Experiments", href: "/experiments" }]}
      description="Every variant runs the same profile on the same dataset snapshot. The first one is the control that the others are compared with."
    >
      <Loaded query={profiles}>
        {(data) =>
          data.items.length === 0 ? (
            <EmptyState
              title="You need a profile first"
              action={
                <Button asChild variant="primary">
                  <Link href="/evaluations/new">Create a profile</Link>
                </Button>
              }
            >
              It says which dataset and metrics the variants share.
            </EmptyState>
          ) : (
            <ExperimentForm profiles={data.items} />
          )
        }
      </Loaded>
    </Page>
  );
}

function ExperimentForm({ profiles }: { profiles: ProfileOut[] }) {
  const router = useRouter();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      hypothesis: "",
      profile_id: "",
      variants: [
        { label: "Control", ...blank },
        { label: "Variant B", ...blank },
      ],
    },
  });
  const { fields, append, remove } = useFieldArray({ control: form.control, name: "variants" });
  const [profileId, variants] = useWatch({ control: form.control, name: ["profile_id", "variants"] });
  const profile = profiles.find((item) => item.id === profileId);
  const versions = useApi<VersionOut[]>(profile ? `/projects/${profile.project_id}/versions` : null);
  const providers = useApi<ProviderOut[]>("/providers");
  const create = useAction(
    (values: Values) =>
      api.post<ExperimentOut>("/experiments", {
        ...values,
        variants: values.variants.map((item) => ({
          label: item.label,
          project_version_id: item.project_version_id || null,
          provider_config_id: item.provider_config_id || null,
          model: item.model.trim() || null,
        })),
      }),
    { onSuccess: (experiment) => router.push(`/experiments/${experiment.id}`), quiet: true },
  );
  const { errors } = form.formState;
  const same =
    new Set(variants.map((item) => [item.project_version_id, item.provider_config_id, item.model].join()))
      .size < variants.length;

  return (
    <form className="max-w-4xl space-y-8" onSubmit={form.handleSubmit((values) => create.mutate(values))}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" error={errors.name?.message}>
          <Input placeholder="Large model on support cases" {...form.register("name")} />
        </Field>
        <Field
          label="Profile"
          error={errors.profile_id?.message}
          hint="Sets the dataset, metrics and defaults."
        >
          <Select {...form.register("profile_id")}>
            <option value="">Choose a profile</option>
            {profiles.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="What do you expect?" optional className="sm:col-span-2">
          <Textarea rows={2} {...form.register("hypothesis")} />
        </Field>
      </div>
      <Section
        title="Variants"
        description="Change one thing at a time. Anything left on the profile’s setting is the same for all variants."
        actions={
          <Button
            size="sm"
            disabled={fields.length >= 6}
            onClick={() => append({ label: `Variant ${String.fromCharCode(65 + fields.length)}`, ...blank })}
          >
            <Plus /> Add variant
          </Button>
        }
      >
        <ol className="space-y-3">
          {fields.map((field, index) => (
            <li key={field.id}>
              <Panel className="grid gap-4 p-4 sm:grid-cols-[1fr_1fr_1fr_1fr_auto]">
                <Field
                  label={index === 0 ? "Name (control)" : "Name"}
                  error={errors.variants?.[index]?.label?.message}
                >
                  <Input {...form.register(`variants.${index}.label`)} />
                </Field>
                <Field label="Version">
                  <Select {...form.register(`variants.${index}.project_version_id`)}>
                    <option value="">From the profile</option>
                    {versions.data?.map((version) => (
                      <option key={version.id} value={version.id}>
                        {version.label}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Provider">
                  <Select {...form.register(`variants.${index}.provider_config_id`)}>
                    <option value="">From the profile</option>
                    {providers.data?.map((provider) => (
                      <option key={provider.id} value={provider.id}>
                        {provider.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Model">
                  <Input
                    list="models"
                    placeholder="From the profile"
                    {...form.register(`variants.${index}.model`)}
                  />
                </Field>
                <Button
                  variant="ghost"
                  size="icon"
                  className="mt-[26px]"
                  aria-label={`Remove variant ${index + 1}`}
                  disabled={fields.length <= 2}
                  onClick={() => remove(index)}
                >
                  <Trash2 />
                </Button>
              </Panel>
            </li>
          ))}
        </ol>
        <datalist id="models">
          {[...REFERENCE_MODELS, ...(providers.data ?? []).flatMap((item) => item.default_model ?? [])].map(
            (model) => (
              <option key={model} value={model} />
            ),
          )}
        </datalist>
        {profile && same && (
          <Notice tone="warn">Two variants have the same settings, so they test the same thing.</Notice>
        )}
      </Section>
      <FormError>{create.error?.message}</FormError>
      <Button type="submit" variant="primary" pending={create.isPending}>
        Start experiment
      </Button>
    </form>
  );
}
