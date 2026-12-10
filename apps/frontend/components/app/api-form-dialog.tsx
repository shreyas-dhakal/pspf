"use client";

import * as React from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/app/field";
import { api, type RequestOptions } from "@/lib/api";
import { useOrgMutation } from "@/lib/hooks";
import { label as labelOf } from "@/lib/format";

export interface FieldSpec {
  name: string;
  label: string;
  type?: "text" | "textarea" | "number" | "select" | "date" | "checkbox";
  options?: string[];
  required?: boolean;
  hint?: string;
  defaultValue?: string | number | boolean | null;
  min?: number;
  max?: number;
}

type Values = Record<string, string | number | boolean | undefined>;

function buildSchema(fields: FieldSpec[]) {
  const shape: Record<string, z.ZodType> = {};
  for (const f of fields) {
    if (f.type === "checkbox") shape[f.name] = z.boolean().optional();
    else if (f.type === "number") {
      let n = z.number({ error: `${f.label} must be a number` });
      if (f.min !== undefined) n = n.min(f.min, `${f.label} must be at least ${f.min}`);
      if (f.max !== undefined) n = n.max(f.max, `${f.label} must be at most ${f.max}`);
      shape[f.name] = f.required ? n : n.optional();
    } else shape[f.name] = f.required ? z.string().trim().min(1, `${f.label} is required`) : z.string().optional();
  }
  return z.object(shape);
}

export function ApiFormDialog({
  open,
  onOpenChange,
  title,
  description,
  fields,
  submitLabel = "Save",
  endpoint,
  method = "POST",
  mapBody,
  invalidate,
  success,
  onDone,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  description?: string;
  fields: FieldSpec[];
  submitLabel?: string;
  endpoint: string;
  method?: RequestOptions["method"];
  mapBody?: (v: Record<string, unknown>) => unknown;
  invalidate: string[][];
  success: string;
  onDone?: (res: unknown) => void;
}) {
  const schema = React.useMemo(() => buildSchema(fields), [fields]);
  const defaults = React.useMemo(
    () => Object.fromEntries(fields.map((f) => [f.name, f.defaultValue ?? (f.type === "checkbox" ? false : f.type === "number" ? undefined : "")])),
    [fields],
  );
  const form = useForm<Values>({ resolver: zodResolver(schema) as never, defaultValues: defaults as Values });
  const errs = form.formState.errors;

  React.useEffect(() => {
    if (open) form.reset(defaults as Values);
  }, [open, defaults, form]);

  const m = useOrgMutation(
    (body: unknown) => api(endpoint, { method, body }),
    { invalidate, success, onSuccess: (res) => { onOpenChange(false); onDone?.(res); } },
  );

  const submit = form.handleSubmit((v) => {
    const clean: Record<string, unknown> = {};
    for (const f of fields) {
      const val = v[f.name];
      clean[f.name] = val === "" || val === undefined ? null : val;
    }
    m.mutate(mapBody ? mapBody(clean) : clean);
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3" noValidate>
          {fields.map((f) => {
            const id = `f-${f.name}`;
            const err = errs[f.name]?.message as string | undefined;
            if (f.type === "checkbox")
              return (
                <div key={f.name} className="flex items-center gap-2">
                  <Checkbox id={id} checked={!!form.watch(f.name)} onCheckedChange={(c) => form.setValue(f.name, !!c)} />
                  <Label htmlFor={id} className="font-normal">{f.label}</Label>
                </div>
              );
            return (
              <Field key={f.name} id={id} label={f.label + (f.required ? " *" : "")} hint={f.hint} error={err}>
                {f.type === "textarea" ? (
                  <Textarea id={id} rows={3} {...form.register(f.name)} />
                ) : f.type === "select" ? (
                  <Select value={String(form.watch(f.name) ?? "")} onValueChange={(v) => form.setValue(f.name, v ?? "", { shouldValidate: true })}>
                    <SelectTrigger id={id} className="w-full"><SelectValue placeholder="Select…">{(v: string) => (v ? labelOf(v) : "Select…")}</SelectValue></SelectTrigger>
                    <SelectContent>{f.options?.map((o) => <SelectItem key={o} value={o}>{labelOf(o)}</SelectItem>)}</SelectContent>
                  </Select>
                ) : f.type === "number" ? (
                  <Input id={id} type="number" step="any" {...form.register(f.name, { setValueAs: (x) => (x === "" || x === undefined ? undefined : Number(x)) })} />
                ) : (
                  <Input id={id} type={f.type === "date" ? "date" : "text"} {...form.register(f.name)} />
                )}
              </Field>
            );
          })}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={m.isPending}>{m.isPending ? "Saving…" : submitLabel}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
