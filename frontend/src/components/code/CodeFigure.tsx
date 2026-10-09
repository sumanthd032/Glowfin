// Cited code shown in place, beside the sentence it supports: the file, the line range and the
// definition it sits in, the cited lines marked (in the lure colour when the reader is looking at
// them), a line or two of context, and links to the editor and the forge. Long ranges fold after
// a screenful. The figure keeps its height while it loads, so the page doesn't jump.

import { useState } from "react";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { PrismAsyncLight as SyntaxHighlighter } from "react-syntax-highlighter";
import { Code2, Link2, Maximize2 } from "lucide-react";

import { api } from "../../lib/api";
import { cn } from "../../lib/utils";
import { codeTheme, prismLanguage, TONES, type Tone } from "./highlight";

interface Props {
  repoId: string;
  file: string;
  start: number;
  end: number;
  symbol?: string | null;
  tone?: Tone;
  /** Lines shown around the cited ones. */
  context?: number;
  /** Cited lines shown before the rest fold away. */
  fold?: number;
  /** Open the code in the drawer, with more of the file around it. */
  onExpand?: () => void;
  /** Shown before the path, e.g. "Source 2 of 3". */
  label?: ReactNode;
  className?: string;
}

const LINE_PX = 21.9; // 12.5px * 1.75

const theme = codeTheme();

export function CodeFigure({
  repoId,
  file,
  start,
  end,
  symbol,
  tone = "idle",
  context = 1,
  fold = 16,
  onExpand,
  label,
  className,
}: Props) {
  const [unfolded, setUnfolded] = useState(false);
  const excerpt = useQuery({
    queryKey: ["excerpt", repoId, file, start, end, context],
    queryFn: () => api.fileExcerpt(repoId, file, start, end, context),
    staleTime: 10 * 60_000,
    retry: false,
  });
  const colours = TONES[tone];
  const data = excerpt.data;
  const cited = end - start + 1;
  const folds = cited > fold + 4 && !unfolded;

  // The lines to draw: everything, or up to the fold.
  let lines = data?.lines ?? [];
  let hidden = 0;
  if (data && folds) {
    const keep = start - data.first + fold;
    hidden = Math.max(0, data.lines.length - keep);
    lines = data.lines.slice(0, keep);
  }
  const expected = Math.min(cited, folds ? fold : cited) + 2 * context;

  return (
    <figure
      aria-label={`${file}, ${end !== start ? `lines ${start} to ${end}` : `line ${start}`}`}
      className={cn(
        "m-0 min-w-0 overflow-hidden rounded-[10px] border bg-base transition-colors duration-150",
        tone === "active" ? "border-lure/80" : "border-border-subtle",
        className,
      )}
    >
      <figcaption className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-border-subtle px-3 py-2 font-mono text-xs">
        {label && (
          <span className="font-sans text-text-secondary">{label}</span>
        )}
        <span className="min-w-0 break-all text-text-soft">{file}</span>
        <span className="text-text-secondary">
          {end !== start ? `${start}-${end}` : start}
          {symbol ? ` · ${symbol}` : ""}
        </span>
        <span className="ml-auto flex items-center gap-0.5 font-sans">
          {data?.links.editor && (
            <a
              href={data.links.editor}
              className="inline-flex min-h-[28px] items-center gap-1.5 rounded-md px-2 text-[12px] text-link hover:bg-muted hover:text-[#ddd6fe]"
              title="Open these lines in your editor (choose it in Settings)"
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
              aria-label="Permalink to these lines at the indexed commit"
              title="Permalink at the indexed commit"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-text-secondary hover:bg-muted hover:text-text-primary"
            >
              <Link2 size={14} />
            </a>
          )}
          {onExpand && (
            <button
              type="button"
              onClick={onExpand}
              aria-label="Read more of the file around these lines"
              title="Read more of the file around these lines"
              className="inline-flex h-7 w-7 items-center justify-center rounded-md text-text-secondary hover:bg-muted hover:text-text-primary"
            >
              <Maximize2 size={13} />
            </button>
          )}
        </span>
      </figcaption>

      {excerpt.isLoading && (
        <div
          aria-label="Reading the code"
          className="flex flex-col justify-center gap-[9px] px-4 py-2"
          style={{ height: Math.min(expected, 20) * LINE_PX + 16 }}
        >
          {Array.from({ length: Math.min(expected, 20) }, (_, i) => (
            <span
              key={i}
              className="block h-[11px] animate-pulse rounded bg-muted"
              style={{ width: `${30 + ((i * 37) % 55)}%` }}
            />
          ))}
        </div>
      )}

      {excerpt.isError && (
        <p className="px-4 py-3 text-[13px] leading-relaxed text-text-soft">
          Couldn't read these lines: {excerpt.error.message}. The file may have
          changed since the repository was indexed.
        </p>
      )}

      {data && (
        <div className="overflow-x-auto">
          <SyntaxHighlighter
            language={prismLanguage(data.language)}
            style={theme}
            showLineNumbers
            startingLineNumber={data.first}
            wrapLines
            lineNumberStyle={(n: number) => ({
              minWidth: "3.2em",
              paddingRight: "1em",
              color:
                n >= data.start && n <= data.end ? colours.number : "#6e7681",
              userSelect: "none",
            })}
            lineProps={(n: number) => {
              const on = n >= data.start && n <= data.end;
              return {
                style: {
                  display: "block",
                  padding: on ? "0 14px 0 10px" : "0 14px 0 12px",
                  borderLeft: on
                    ? `2px solid ${colours.border}`
                    : "2px solid transparent",
                  background: on ? colours.background : undefined,
                  transition: "background-color 150ms, border-color 150ms",
                },
              } as React.HTMLProps<HTMLElement>;
            }}
            codeTagProps={{
              style: { display: "block", minWidth: "max-content" },
            }}
          >
            {lines.join("\n")}
          </SyntaxHighlighter>
          {hidden > 0 && (
            <button
              type="button"
              onClick={() => setUnfolded(true)}
              className="flex w-full items-center justify-center gap-2 border-t border-border-subtle py-1.5 text-xs text-text-secondary hover:bg-muted/60 hover:text-text-primary"
            >
              Show {hidden} more line{hidden === 1 ? "" : "s"}
            </button>
          )}
        </div>
      )}
    </figure>
  );
}
