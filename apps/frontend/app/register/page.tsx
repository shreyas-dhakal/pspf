"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { AuthCard } from "@/components/app/auth-card";
import { Field } from "@/components/app/field";
import { useAuth } from "@/lib/auth";
import { errorMessage } from "@/lib/api";

const schema = z
  .object({
    display_name: z.string().min(1, "Enter your name"),
    email: z.string().email("Enter a valid email address"),
    password: z.string().min(12, "Use at least 12 characters"),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });
type Values = z.infer<typeof schema>;

export default function RegisterPage() {
  const { register: registerUser } = useAuth();
  const router = useRouter();
  const [error, setError] = React.useState<string | null>(null);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { display_name: "", email: "", password: "", confirm: "" } });
  const errs = form.formState.errors;

  const onSubmit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      await registerUser(v.email, v.password, v.display_name);
      router.replace("/onboarding");
    } catch (e) {
      setError(errorMessage(e));
    }
  });

  return (
    <AuthCard title="Create your account" description="You will create an organisation and assessment scope next." footer={<>Already registered? <Link className="text-foreground underline underline-offset-4" href="/login">Sign in</Link></>}>
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
        <Field id="display_name" label="Name" error={errs.display_name?.message}>
          <Input id="display_name" autoComplete="name" {...form.register("display_name")} />
        </Field>
        <Field id="email" label="Email" error={errs.email?.message}>
          <Input id="email" type="email" autoComplete="email" {...form.register("email")} />
        </Field>
        <Field id="password" label="Password" hint="Minimum 12 characters." error={errs.password?.message}>
          <Input id="password" type="password" autoComplete="new-password" {...form.register("password")} />
        </Field>
        <Field id="confirm" label="Confirm password" error={errs.confirm?.message}>
          <Input id="confirm" type="password" autoComplete="new-password" {...form.register("confirm")} />
        </Field>
        <Button type="submit" className="w-full" disabled={form.formState.isSubmitting}>{form.formState.isSubmitting ? "Creating account…" : "Create account"}</Button>
      </form>
    </AuthCard>
  );
}
