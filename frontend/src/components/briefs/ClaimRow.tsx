// One claim of a brief: the sentence on the left with how well its code supports it, and the
// code it cites on the right. The claim the reader is on is marked in the lure colour; up to two
// sources show at once, more fold behind a button.

import { memo, useState } from "react";
import Markdown, { type Components } from "react-markdown";

import type { Claim } from "../../lib/answer";
import type { SentenceCheck } from "../../lib/types";
import { cn } from "../../lib/utils";
import { CodeFigure } from "../code/CodeFigure";

const LABEL: Record<
  SentenceCheck["label"],
  { text: string; className: string; hint: string }
> = {
  verified: {
    text: "Verified",
    className: "text-[#7ee2a0]",
    hint: "The cited lines support this sentence",
  },
  weak: {
    text: "Partly supported",
    className: "text-[#f0b860]",
    hint: "The cited lines only partly support this sentence: read them before relying on it",
  },
  unsupported: {
    text: "Not confirmed",
    className: "text-[#ff9b94]",
    hint: "The checker couldn't confirm this sentence from its cited lines: read them before relying on it",
  },
};

const inline: Components = {
  p: ({ children }) => <>{children}</>,
  a: ({ href, children }) => (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="text-link underline underline-offset-2"
    >
      {children}
    </a>
  ),
  code: ({ children }) => (
    <code className="rounded-[5px] bg-muted px-[0.35em] py-[0.08em] font-mono text-[0.87em] text-text-primary">
      {children}
    </code>
  ),
  strong: ({ children }) => (
    <strong className="font-semibold">{children}</strong>
  ),
};

/** A sentence's inline Markdown: `code`, **bold**, links. */
export const InlineMarkdown = memo(function InlineMarkdown({
  text,
}: {
  text: string;
}) {
  return (
    <Markdown
      components={inline}
      allowedElements={["p", "a", "code", "strong", "em"]}
      unwrapDisallowed
    >
      {text}
    </Markdown>
  );
});

export function ClaimLabel({
  check,
  pending,
}: {
  check: SentenceCheck | null;
  pending: boolean;
}) {
  if (!check) {
    return (
      <span className="text-xs text-text-secondary">
        {pending ? "Citation checked · scoring support" : "Citation checked"}
      </span>
    );
  }
  const label = LABEL[check.label];
  return (
    <span
      className={cn("text-xs", label.className)}
      title={`${label.hint} (support score ${check.score.toFixed(2)})`}
    >
      {label.text}
    </span>
  );
}

interface Props {
  repoId: string;
  claim: Claim;
  active: boolean;
  pending: boolean;
  onActivate: () => void;
  onExpand: (citeIndex: number) => void;
  id: string;
}

export function ClaimRow({
  repoId,
  claim,
  active,
  pending,
  onActivate,
  onExpand,
  id,
}: Props) {
  const [more, setMore] = useState(false);
  const shown = more ? claim.cites : claim.cites.slice(0, 2);
  const hidden = claim.cites.length - shown.length;
  return (
    <section
      id={id}
      aria-label={`Claim ${claim.n}`}
      onMouseEnter={onActivate}
      onFocusCapture={onActivate}
      className="animate-claim grid scroll-mt-24 grid-cols-1 items-start gap-x-8 gap-y-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]"
    >
      <div className="flex gap-3.5">
        <span
          aria-hidden="true"
          className={cn(
            "w-6 flex-none text-right font-display text-[26px] leading-[1.1] transition-colors",
            active ? "text-lure" : "text-[#6e7681]",
          )}
        >
          {claim.n}
        </span>
        <div className="flex min-w-0 flex-col gap-2">
          <p className="m-0 text-[16px] leading-[1.65] text-text-primary [overflow-wrap:anywhere]">
            <InlineMarkdown text={claim.text} />
          </p>
          {claim.cites.length > 0 ? (
            <ClaimLabel check={claim.check} pending={pending} />
          ) : (
            <span className="text-xs text-text-secondary">No citation</span>
          )}
        </div>
      </div>
      {claim.cites.length > 0 && (
        <div className="flex min-w-0 flex-col gap-2">
          {shown.map((c, i) => (
            <CodeFigure
              key={c.key}
              repoId={repoId}
              file={c.file}
              start={c.start}
              end={c.end}
              symbol={c.symbol}
              tone={active && i === 0 ? "active" : "idle"}
              label={
                claim.cites.length > 1
                  ? `${i + 1} of ${claim.cites.length}`
                  : undefined
              }
              onExpand={() => onExpand(i)}
            />
          ))}
          {hidden > 0 && (
            <button
              type="button"
              onClick={() => setMore(true)}
              className="self-start rounded-md px-2 py-1 text-xs text-text-secondary hover:bg-muted hover:text-text-primary"
            >
              Show {hidden} more source{hidden === 1 ? "" : "s"}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
