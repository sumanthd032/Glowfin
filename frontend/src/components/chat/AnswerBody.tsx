// An answer's text: Markdown, with each `[file:start-end]` citation shown as a numbered pill that
// opens the cited lines. Links to anything but citations open in a new tab.

import { memo, useMemo } from "react";
import Markdown, { type Components } from "react-markdown";

import {
  CITATION_RE,
  citationKey,
  citationLabel,
  type NumberedCitation,
} from "../../lib/answer";
import { cn } from "../../lib/utils";

interface Props {
  content: string;
  numbered: NumberedCitation[];
  activeKey: string | null;
  onCite: (key: string) => void;
}

function AnswerBodyImpl({ content, numbered, activeKey, onCite }: Props) {
  const byNumber = useMemo(
    () => new Map(numbered.map((c) => [String(c.n), c])),
    [numbered],
  );

  const markdown = useMemo(() => {
    const numbers = new Map(numbered.map((c) => [c.key, c.n]));
    return content.replace(
      CITATION_RE,
      (match, file: string, s: string, e?: string) => {
        const n = numbers.get(
          citationKey(file, Number(s), e ? Number(e) : Number(s)),
        );
        return n ? `[${n}](#cite-${n})` : match;
      },
    );
  }, [content, numbered]);

  const components = useMemo<Components>(
    () => ({
      a({ href, children }) {
        if (href?.startsWith("#cite-")) {
          const cite = byNumber.get(href.slice(6));
          if (cite) {
            const active = cite.key === activeKey;
            return (
              <button
                type="button"
                onClick={() => onCite(cite.key)}
                aria-label={`Citation ${cite.n}: ${citationLabel(cite)}`}
                aria-pressed={active}
                title={
                  citationLabel(cite) + (cite.symbol ? ` (${cite.symbol})` : "")
                }
                className={cn(
                  "mx-0.5 inline-flex h-5 min-w-[20px] items-center justify-center rounded-full px-1.5 align-[2px] text-[11px] font-semibold leading-none transition-colors",
                  active
                    ? "bg-pill text-pill-ink ring-1 ring-accent-purple/60"
                    : "bg-muted text-text-soft hover:bg-pill hover:text-pill-ink",
                )}
              >
                {cite.n}
              </button>
            );
          }
        }
        return (
          <a href={href} target="_blank" rel="noreferrer noopener">
            {children}
          </a>
        );
      },
    }),
    [byNumber, activeKey, onCite],
  );

  return (
    <div className="answer-prose">
      <Markdown components={components}>{markdown}</Markdown>
    </div>
  );
}

export const AnswerBody = memo(AnswerBodyImpl);
