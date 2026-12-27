"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { RegisterForm } from "@/components/register-form";
import { useTitle } from "@/lib/hooks";
import { useSession } from "@/lib/session";

export default function RegisterPage() {
  useTitle("Create an account");
  const router = useRouter();
  const { status, current } = useSession();
  useEffect(() => {
    if (status === "signed-in") router.replace(current ? "/dashboard" : "/onboarding");
  }, [status, current, router]);
  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold tracking-tight">Create an account</h1>
      <RegisterForm />
      <p className="text-ink-2">
        Already have one?{" "}
        <Link href="/login" className="text-accent hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
