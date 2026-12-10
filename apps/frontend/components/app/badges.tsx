import { cn } from "@/lib/utils";
import { label } from "@/lib/format";

export type Tone = "critical" | "high" | "medium" | "low" | "ok" | "info" | "neutral";

const toneClass: Record<Tone, string> = {
  critical: "border-risk-critical/40 bg-risk-critical/10 text-risk-critical",
  high: "border-risk-high/40 bg-risk-high/10 text-risk-high",
  medium: "border-risk-medium/40 bg-risk-medium/10 text-risk-medium",
  low: "border-risk-low/40 bg-risk-low/10 text-risk-low",
  ok: "border-risk-ok/40 bg-risk-ok/10 text-risk-ok",
  info: "border-risk-info/40 bg-risk-info/10 text-risk-info",
  neutral: "border-border bg-muted text-muted-foreground",
};

/** Semantic colour is applied only to values that carry risk/lifecycle meaning; everything else stays neutral. */
const TONES: Record<string, Tone> = {
  critical: "critical", high: "high", medium: "medium", moderate: "medium", low: "low", very_low: "low",
  confirmed_legacy: "critical", potential_legacy: "high", conflicting_evidence: "medium", conflicting: "medium",
  not_legacy: "ok", insufficient_information: "neutral",
  eol: "critical", end_all_verified_support: "critical", end_standard_support: "high", extended_support: "medium",
  approaching_eos: "medium", supported: "ok", unknown: "neutral", public: "high",
  open: "high", under_review: "medium", mitigated: "ok", resolved: "ok", not_affected: "ok", risk_accepted: "info",
  org_confirmed: "ok", evidence_available: "ok", evidence_missing: "high", in_progress: "info",
  pending_human_review: "medium", not_assessed: "neutral", not_applicable: "neutral",
  approved: "ok", rejected: "neutral", proposed: "info", verified: "ok", implemented: "ok", done: "ok",
  failed: "critical", succeeded: "ok", running: "info", queued: "neutral", cancelled: "neutral",
  confirmed: "ok", unreviewed: "neutral", inferred: "info", observed: "neutral", candidate: "info",
  draft: "neutral", in_review: "medium", exported: "ok", mandatory: "info",
};

export function toneFor(value: unknown): Tone {
  return TONES[String(value ?? "").toLowerCase()] ?? "neutral";
}

export function StatusBadge({ value, tone, className }: { value: unknown; tone?: Tone; className?: string }) {
  const t = tone ?? toneFor(value);
  return (
    <span
      className={cn(
        "inline-flex items-center whitespace-nowrap rounded-md border px-1.5 py-0.5 text-xs font-medium leading-none",
        toneClass[t],
        className,
      )}
    >
      {label(value)}
    </span>
  );
}

export function SeverityDot({ value }: { value: unknown }) {
  const t = toneFor(value);
  const bg: Record<Tone, string> = {
    critical: "bg-risk-critical", high: "bg-risk-high", medium: "bg-risk-medium", low: "bg-risk-low",
    ok: "bg-risk-ok", info: "bg-risk-info", neutral: "bg-muted-foreground/50",
  };
  return <span aria-hidden className={cn("inline-block size-2 rounded-full", bg[t])} />;
}
