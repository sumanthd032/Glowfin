// A fact-check: the statement and the verdict on the left, the code that decides it on the
// right, laid out like a claim of a brief.

import { ShieldCheck, X } from "lucide-react";

import type { CheckResult as CheckResultModel } from "../../lib/types";
import { cn } from "../../lib/utils";
import { CodeFigure } from "../code/CodeFigure";
import { InlineMarkdown } from "./ClaimRow";

const VERDICT: Record<
  CheckResultModel["status"],
  { title: string; className: string }
> = {
  supported: { title: "Supported by the code", className: "text-[#7ee2a0]" },
  contradicted: {
    title: "Contradicted by the code",
    className: "text-[#ff9b94]",
  },
  stale: {
    title: "Names something the code doesn't have",
    className: "text-[#ff9b94]",
  },
  not_found: {
    title: "Not settled by the code",
    className: "text-[#f0b860]",
  },
};

export function CheckResult({
  repoId,
  statement,
  result,
  onClose,
}: {
  repoId: string;
  statement: string;
  result: CheckResultModel;
  onClose: () => void;
}) {
  const verdict = VERDICT[result.status];
  const hasCode = Boolean(result.code_file && result.code_start);
  return (
    <section
      aria-label="Fact-check"
      className="animate-claim flex flex-col gap-4 rounded-[10px] border border-border-subtle bg-base p-4 sm:p-5"
      role="status"
    >
      <div className="flex items-center gap-2">
        <ShieldCheck
          size={16}
          className={verdict.className}
          aria-hidden="true"
        />
        <h2 className={cn("text-sm font-semibold", verdict.className)}>
          {verdict.title}
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close the check"
          className="icon-btn ml-auto h-8 w-8"
        >
          <X size={15} />
        </button>
      </div>
      <div className="grid grid-cols-1 items-start gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="flex min-w-0 flex-col gap-3">
          <blockquote className="border-l-2 border-border-strong pl-3 text-[15px] leading-relaxed text-text-primary">
            <InlineMarkdown text={statement} />
          </blockquote>
          {result.reason && (
            <p className="text-sm leading-relaxed text-text-soft">
              <InlineMarkdown text={result.reason} />
            </p>
          )}
          {result.suggestion && (
            <p className="text-sm text-text-soft">
              The code has{" "}
              <code className="rounded bg-muted px-1 font-mono text-[13px]">
                {result.suggestion}
              </code>{" "}
              instead.
            </p>
          )}
        </div>
        {hasCode ? (
          <CodeFigure
            repoId={repoId}
            file={result.code_file as string}
            start={result.code_start as number}
            end={result.code_end ?? (result.code_start as number)}
            symbol={result.code_symbol}
            tone="active"
          />
        ) : (
          <p className="rounded-[10px] border border-dashed border-border-default px-4 py-3 text-sm text-text-secondary">
            No code in the index speaks to this statement.
          </p>
        )}
      </div>
    </section>
  );
}
