// The cited-code panel: the cited lines highlighted in their file with a few lines around them,
// previous/next across the answer's citations, open in editor, permalink, "ask about this" and
// the call flow of the definition shown.

import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { PrismAsyncLight as SyntaxHighlighter } from "react-syntax-highlighter";
import { oneDark } from "react-syntax-highlighter/dist/esm/styles/prism";
import {
  ChevronLeft,
  ChevronRight,
  Code2,
  ExternalLink,
  Link2,
  Loader2,
  MessageSquarePlus,
  Workflow,
  X,
} from "lucide-react";

import { api } from "../../lib/api";
import { citationLabel } from "../../lib/answer";
import { cn } from "../../lib/utils";

export interface CodeSpan {
  key: string;
  file: string;
  start: number;
  end: number;
  symbol?: string | null;
}

interface Props {
  repoId: string;
  spans: CodeSpan[];
  index: number;
  onIndex: (index: number) => void;
  onClose: () => void;
  onAskAbout?: (span: CodeSpan) => void;
  /** Show what calls the definition and what it calls (offered when the span names one). */
  onCallFlow?: (span: CodeSpan) => void;
  /** What the cited lines are evidence for (the sentences citing them). */
  note?: (span: CodeSpan) => ReactNode;
  /** "Citation" in answers, "Code" for a fact-check. */
  noun?: string;
}

const PRISM_LANGUAGES: Record<string, string> = {
  c_sharp: "csharp",
  csharp: "csharp",
  shell: "bash",
  sh: "bash",
  dockerfile: "docker",
  yml: "yaml",
  tsx: "tsx",
  jsx: "jsx",
  text: "text",
};

// The Observatory surfaces under the One Dark token colours.
const codeStyle = {
  ...oneDark,
  'pre[class*="language-"]': {
    ...oneDark['pre[class*="language-"]'],
    background: "transparent",
    margin: 0,
    padding: "10px 0",
    fontSize: "12.5px",
    lineHeight: "1.75",
    fontFamily: '"JetBrains Mono", ui-monospace, monospace',
  },
  'code[class*="language-"]': {
    ...oneDark['code[class*="language-"]'],
    background: "transparent",
    fontFamily: '"JetBrains Mono", ui-monospace, monospace',
    textShadow: "none",
  },
};

export function CodePanel({
  repoId,
  spans,
  index,
  onIndex,
  onClose,
  onAskAbout,
  onCallFlow,
  note,
  noun = "Citation",
}: Props) {
  const span = spans[Math.min(index, spans.length - 1)];
  const scroller = useRef<HTMLDivElement>(null);
  const excerpt = useQuery({
    queryKey: ["excerpt", repoId, span?.file, span?.start, span?.end],
    queryFn: () => api.fileExcerpt(repoId, span.file, span.start, span.end, 10),
    enabled: Boolean(span),
    staleTime: 5 * 60_000,
    retry: false,
  });

  useEffect(() => {
    const target = scroller.current?.querySelector<HTMLElement>(
      "[data-cited='first']",
    );
    if (target && scroller.current) {
      scroller.current.scrollTop = Math.max(0, target.offsetTop - 64);
    }
  }, [excerpt.data]);

  if (!span) return null;
  const data = excerpt.data;
  const language = data
    ? (PRISM_LANGUAGES[data.language] ?? data.language)
    : "text";

  return (
    <section
      aria-label="Cited code"
      className="flex h-full min-h-0 flex-col border-l border-[#1c2128] bg-base"
    >
      <div className="flex items-center gap-1 border-b border-[#1c2128] py-2 pl-4 pr-2">
        <h2 className="text-sm font-medium" aria-live="polite">
          {spans.length > 1 ? `${noun} ${index + 1} of ${spans.length}` : noun}
        </h2>
        {spans.length > 1 && (
          <>
            <button
              type="button"
              onClick={() => onIndex((index - 1 + spans.length) % spans.length)}
              aria-label={`Previous ${noun.toLowerCase()} ([)`}
              title="Previous ([)"
              className="icon-btn h-8 w-8"
            >
              <ChevronLeft size={16} />
            </button>
            <button
              type="button"
              onClick={() => onIndex((index + 1) % spans.length)}
              aria-label={`Next ${noun.toLowerCase()} (])`}
              title="Next (])"
              className="icon-btn h-8 w-8"
            >
              <ChevronRight size={16} />
            </button>
          </>
        )}
        <div className="flex-1" />
        <button
          type="button"
          onClick={onClose}
          aria-label="Close the code panel (Esc)"
          title="Close (Esc)"
          className="icon-btn h-8 w-8"
        >
          <X size={16} />
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="break-all font-mono text-[13px] text-text-soft">
            {span.file}
          </p>
          <p className="mt-0.5 font-mono text-xs text-text-secondary">
            {span.end !== span.start
              ? `lines ${span.start}-${span.end}`
              : `line ${span.start}`}
            {span.symbol ? ` · ${span.symbol}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          {data?.links.editor && (
            <a
              href={data.links.editor}
              className="btn-secondary min-h-[32px] rounded-lg px-2.5 text-xs"
              title="Open in your editor (choose the editor in Settings)"
            >
              <Code2 size={13} aria-hidden="true" />
              Open in editor
            </a>
          )}
          {data?.links.permalink && (
            <a
              href={data.links.permalink}
              target="_blank"
              rel="noreferrer noopener"
              className="btn-secondary min-h-[32px] rounded-lg px-2.5 text-xs"
              title="These lines at the indexed commit"
            >
              <Link2 size={13} aria-hidden="true" />
              Permalink
              <ExternalLink size={11} aria-hidden="true" />
            </a>
          )}
        </div>
      </div>

      <div
        ref={scroller}
        className="relative mx-3 min-h-0 flex-1 overflow-auto rounded-xl border border-[#1c2128] bg-void"
      >
        {excerpt.isLoading && (
          <div className="flex items-center gap-2 p-4 text-sm text-text-secondary">
            <Loader2 size={15} className="animate-spin" /> Reading {span.file}
          </div>
        )}
        {excerpt.isError && (
          <p className="p-4 text-sm text-text-soft">
            {excerpt.error.message}. The file may have changed since it was
            indexed; re-index the repository to refresh it.
          </p>
        )}
        {data && (
          <SyntaxHighlighter
            language={language}
            style={codeStyle}
            showLineNumbers
            startingLineNumber={data.first}
            wrapLines
            lineNumberStyle={(n: number) => ({
              minWidth: "3em",
              paddingRight: "1em",
              color: n >= data.start && n <= data.end ? "#ddd6fe" : "#6e7681",
              userSelect: "none",
            })}
            lineProps={(n: number) => {
              const cited = n >= data.start && n <= data.end;
              return {
                "data-cited": cited
                  ? n === data.start
                    ? "first"
                    : "yes"
                  : undefined,
                style: {
                  display: "block",
                  padding: "0 14px 0 6px",
                  background: cited ? "#2b2150" : undefined,
                },
              } as React.HTMLProps<HTMLElement>;
            }}
            codeTagProps={{
              style: { display: "block", minWidth: "max-content" },
            }}
          >
            {data.lines.join("\n")}
          </SyntaxHighlighter>
        )}
      </div>

      <div className="flex flex-col gap-2 p-3">
        {note?.(span)}
        {(onAskAbout || (onCallFlow && span.symbol)) && (
          <div className="flex flex-wrap gap-2">
            {onAskAbout && (
              <button
                type="button"
                onClick={() => onAskAbout(span)}
                className={cn("btn-secondary min-w-0 rounded-lg text-xs")}
              >
                <MessageSquarePlus
                  size={14}
                  className="shrink-0"
                  aria-hidden="true"
                />
                <span className="truncate">
                  Ask about{" "}
                  {span.symbol ? (
                    <code className="font-mono">{span.symbol}</code>
                  ) : (
                    citationLabel(span)
                  )}
                </span>
              </button>
            )}
            {onCallFlow && span.symbol && (
              <button
                type="button"
                onClick={() => onCallFlow(span)}
                className="btn-secondary rounded-lg text-xs"
                title="What calls it and what it calls, drawn from the index"
              >
                <Workflow size={14} aria-hidden="true" />
                Call flow
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
