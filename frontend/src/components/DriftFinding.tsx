// One drift finding, laid out like a claim of a brief: what the docs say on the left (where, the
// verdict, why, and the fix when there is one), the code that settles it on the right.

import { Eye, EyeOff, Loader2 } from "lucide-react";

import type {
  DriftFinding as DriftFindingModel,
  DriftKind,
  DriftStatus,
} from "../lib/types";
import { cn } from "../lib/utils";
import { InlineMarkdown } from "./briefs/ClaimRow";
import { CodeFigure } from "./code/CodeFigure";

const STATUS: Record<DriftStatus, { label: string; className: string }> = {
  contradicted: {
    label: "Contradicted by the code",
    className: "text-[#ff9b94]",
  },
  stale: { label: "Out of date", className: "text-[#ff9b94]" },
  not_found: { label: "Not settled", className: "text-[#f0b860]" },
  supported: { label: "Supported", className: "text-[#7ee2a0]" },
};

const KIND: Record<DriftKind, string> = {
  reference: "name check, no LLM",
  value: "value check, no LLM",
  claim: "checked by the LLM",
};

/** A Markdown table row (`| a | b |`) reads better as its cells. */
function statementText(text: string): string {
  const trimmed = text.trim();
  if (!trimmed.startsWith("|")) return text;
  return trimmed
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((cell) => cell.trim())
    .filter(Boolean)
    .join("  ·  ");
}

interface Props {
  repoId: string;
  finding: DriftFindingModel;
  active: boolean;
  onActivate: () => void;
  onToggleSuppressed?: (finding: DriftFindingModel) => void;
  pending?: boolean;
  id: string;
}

export function DriftFinding({
  repoId,
  finding,
  active,
  onActivate,
  onToggleSuppressed,
  pending = false,
  id,
}: Props) {
  const status = STATUS[finding.status];
  const isProblem =
    finding.status === "contradicted" || finding.status === "stale";
  const hasCode = Boolean(finding.code_file && finding.code_start);

  return (
    <section
      id={id}
      aria-label={`${status.label}: ${finding.doc_file} line ${finding.doc_line}`}
      onMouseEnter={onActivate}
      onFocusCapture={onActivate}
      className={cn(
        "grid scroll-mt-24 grid-cols-1 items-start gap-x-8 gap-y-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]",
        finding.suppressed && "opacity-70",
      )}
    >
      <div className="flex min-w-0 flex-col gap-2.5">
        <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-xs">
          <span className={cn("font-medium", status.className)}>
            {status.label}
          </span>
          {finding.kind && (
            <span className="text-text-secondary">· {KIND[finding.kind]}</span>
          )}
        </p>
        <figure className="m-0 flex flex-col gap-1.5">
          <figcaption className="font-mono text-xs text-text-secondary">
            {finding.doc_file}:{finding.doc_line}
          </figcaption>
          <blockquote
            className={cn(
              "border-l-2 pl-3 text-[15px] leading-[1.65] text-text-primary [overflow-wrap:anywhere]",
              active ? "border-lure" : "border-border-strong",
            )}
          >
            <InlineMarkdown text={statementText(finding.claim)} />
          </blockquote>
        </figure>
        {finding.reason && (
          <p className="text-sm leading-relaxed text-text-soft">
            <InlineMarkdown text={finding.reason} />
          </p>
        )}
        {finding.suggestion && (
          <p className="text-sm text-text-soft">
            The code has{" "}
            <code className="rounded bg-muted px-1 font-mono text-[13px] text-text-primary">
              {finding.suggestion}
            </code>
            .
          </p>
        )}
        {onToggleSuppressed &&
          finding.fingerprint &&
          (isProblem || finding.suppressed) && (
            <button
              type="button"
              onClick={() => onToggleSuppressed(finding)}
              disabled={pending}
              title={
                finding.suppressed
                  ? "Show this finding again"
                  : "Not a problem: hide it from this and later reports"
              }
              className="inline-flex min-h-[30px] items-center gap-1.5 self-start rounded-md px-2 text-xs text-text-secondary transition-colors hover:bg-muted hover:text-text-primary disabled:opacity-60"
            >
              {pending ? (
                <Loader2 size={13} className="animate-spin" />
              ) : finding.suppressed ? (
                <Eye size={13} aria-hidden="true" />
              ) : (
                <EyeOff size={13} aria-hidden="true" />
              )}
              {finding.suppressed ? "Restore" : "Dismiss"}
            </button>
          )}
      </div>

      {hasCode ? (
        <CodeFigure
          repoId={repoId}
          file={finding.code_file as string}
          start={finding.code_start as number}
          end={finding.code_end ?? (finding.code_start as number)}
          symbol={finding.code_symbol}
          tone={active ? "active" : "idle"}
        />
      ) : (
        <p className="rounded-[10px] border border-dashed border-border-default px-4 py-3 text-sm leading-relaxed text-text-secondary">
          {finding.status === "stale"
            ? finding.suggestion
              ? "The name isn't in the code any more; the closest match is shown on the left."
              : "The name isn't in the code any more."
            : "No code settles this statement."}
        </p>
      )}
    </section>
  );
}
