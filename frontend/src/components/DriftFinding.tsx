// A single drift finding: the documentation statement (left, amber) beside the code that settles
// it (right, blue), with its status, which check decided it, and a dismiss/restore action.

import { PrismAsyncLight as SyntaxHighlighter } from "react-syntax-highlighter";
import { coldarkDark } from "react-syntax-highlighter/dist/esm/styles/prism";
import { Eye, EyeOff, Loader2 } from "lucide-react";

import type {
  DriftFinding as DriftFindingModel,
  DriftKind,
  DriftStatus,
} from "../lib/types";
import { cn, languageForFile } from "../lib/utils";

const STATUS_STYLE: Record<
  DriftStatus,
  { badge: string; dot: string; label: string }
> = {
  contradicted: {
    badge: "bg-danger/10 text-danger border-danger/30",
    dot: "bg-danger",
    label: "CONTRADICTED",
  },
  stale: {
    badge: "bg-danger/10 text-danger border-danger/30",
    dot: "bg-danger",
    label: "NOT IN THE CODE",
  },
  not_found: {
    badge: "bg-warning/10 text-warning border-warning/30",
    dot: "bg-warning",
    label: "NOT SETTLED",
  },
  supported: {
    badge: "bg-success/10 text-success border-success/30",
    dot: "bg-success",
    label: "SUPPORTED",
  },
};

const KIND_LABEL: Record<DriftKind, string> = {
  reference: "Name check · no LLM",
  value: "Value check · no LLM",
  claim: "Checked by the LLM",
};

function codeSpan(finding: DriftFindingModel): string {
  const { code_file, code_start, code_end } = finding;
  if (code_start == null) return code_file ?? "";
  if (code_end == null || code_end === code_start)
    return `${code_file}:${code_start}`;
  return `${code_file}:${code_start}-${code_end}`;
}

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

/** Text with its `code spans` shown as code. */
function InlineCode({ text }: { text: string }) {
  const parts = text.split(/(`[^`\n]+`)/g);
  return (
    <>
      {parts.map((part, i) =>
        part.length > 2 && part.startsWith("`") && part.endsWith("`") ? (
          <code
            key={i}
            className="rounded bg-muted px-1 py-0.5 font-mono text-[12.5px] not-italic text-text-primary"
          >
            {part.slice(1, -1)}
          </code>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  );
}

function NoCode({ finding }: { finding: DriftFindingModel }) {
  if (finding.status === "stale") {
    return finding.suggestion ? (
      <p className="text-sm text-text-secondary">
        Not found in the code. The closest match is{" "}
        <code className="rounded bg-muted px-1 py-0.5 font-mono text-[13px] text-text-primary">
          {finding.suggestion}
        </code>
        .
      </p>
    ) : (
      <p className="text-sm text-text-secondary">
        Not found in the code; git history shows it used to be there.
      </p>
    );
  }
  return (
    <p className="text-sm text-text-muted">No code settles this statement.</p>
  );
}

interface Props {
  finding: DriftFindingModel;
  onToggleSuppressed?: (finding: DriftFindingModel) => void;
  pending?: boolean;
}

export function DriftFinding({
  finding,
  onToggleSuppressed,
  pending = false,
}: Props) {
  const hasCode =
    Boolean(finding.code_file) && Boolean(finding.code_excerpt.trim());
  const lang = finding.code_file ? languageForFile(finding.code_file) : "text";
  const style = STATUS_STYLE[finding.status];
  const isProblem =
    finding.status === "contradicted" || finding.status === "stale";

  return (
    <article
      className={cn(
        "rounded-xl border border-border-default bg-elevated p-4",
        finding.suppressed && "opacity-70",
      )}
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium",
              style.badge,
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", style.dot)} />
            {style.label}
          </span>
          {finding.kind && (
            <span className="text-xs text-text-muted">
              {KIND_LABEL[finding.kind]}
            </span>
          )}
        </div>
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
              className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle px-2.5 py-1 text-xs text-text-secondary transition-colors hover:border-border-strong hover:text-text-primary disabled:opacity-60"
            >
              {pending ? (
                <Loader2 size={13} className="animate-spin" />
              ) : finding.suppressed ? (
                <Eye size={13} />
              ) : (
                <EyeOff size={13} />
              )}
              {finding.suppressed ? "Restore" : "Dismiss"}
            </button>
          )}
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="min-w-0 rounded-lg border-l-2 border-warning bg-warning/5 p-3">
          <div className="mb-1.5 truncate font-mono text-xs text-text-secondary">
            {finding.doc_file}:{finding.doc_line}
          </div>
          <p className="break-words text-sm italic text-text-primary">
            “<InlineCode text={statementText(finding.claim)} />”
          </p>
        </div>

        <div className="min-w-0 rounded-lg border-l-2 border-info bg-info/5 p-3">
          {hasCode ? (
            <>
              <div className="mb-1.5 truncate font-mono text-xs text-text-secondary">
                {codeSpan(finding)}
                {finding.code_symbol ? ` · ${finding.code_symbol}` : ""}
              </div>
              <div className="overflow-x-auto font-mono text-[13px]">
                <SyntaxHighlighter
                  language={lang}
                  style={coldarkDark}
                  wrapLongLines
                  customStyle={{
                    background: "transparent",
                    margin: 0,
                    padding: 0,
                    fontSize: "13px",
                  }}
                >
                  {finding.code_excerpt.trim()}
                </SyntaxHighlighter>
              </div>
            </>
          ) : (
            <NoCode finding={finding} />
          )}
        </div>
      </div>

      {finding.reason && (
        <p className="mt-3 text-sm text-text-secondary">
          <span className="font-medium text-text-primary">Why: </span>
          <InlineCode text={finding.reason} />
        </p>
      )}
    </article>
  );
}
