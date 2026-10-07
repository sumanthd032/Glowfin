// A code tour: the stops through a feature in reading order, each with a note whose sentences
// cite and were checked against its lines. Choosing a stop (or a cited line range) opens the code
// beside it. Downloads as a VS Code CodeTour or as Markdown.

import { Download, Loader2, Route, Square, X } from "lucide-react";

import type { Tour, TourStep, Usage } from "../../lib/types";
import { cn, downloadText, slugify } from "../../lib/utils";

export interface TourRun {
  topic: string;
  status: string;
  running: boolean;
  tour: Tour | null;
  error: string | null;
  notices: string[];
  usage: Usage | null;
}

interface Props {
  run: TourRun;
  activeIndex: number | null;
  onOpenStep: (index: number, cited?: { start: number; end: number }) => void;
  onStop: () => void;
  onClose: () => void;
}

const PART_RE = /(\[[^[\]\s:]+:\d+(?:-\d+)?\]|`[^`\n]+`)/;
const CITE_RE = /^\[([^[\]\s:]+):(\d+)(?:-(\d+))?\]$/;

/** A note: `code` in the code font, citations as small line-range buttons (with `onCite`). */
export function NoteText({
  text,
  onCite,
}: {
  text: string;
  onCite?: (file: string, start: number, end: number) => void;
}) {
  return (
    <>
      {text.split(PART_RE).map((part, i) => {
        const cite = CITE_RE.exec(part);
        if (cite && onCite) {
          const start = Number(cite[2]);
          const end = Number(cite[3] ?? cite[2]);
          return (
            <button
              key={i}
              type="button"
              onClick={() => onCite(cite[1], start, end)}
              title={`${cite[1]}:${start}${end !== start ? `-${end}` : ""}`}
              className="mx-0.5 inline-flex rounded-md bg-pill px-1.5 align-[1px] font-mono text-[11px] leading-[18px] text-pill-ink hover:bg-[#3a2d6b]"
            >
              {end !== start ? `L${start}-${end}` : `L${start}`}
            </button>
          );
        }
        if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) {
          return (
            <code key={i} className="font-mono text-[0.92em] text-text-primary">
              {part.slice(1, -1)}
            </code>
          );
        }
        return part;
      })}
    </>
  );
}

function stepState(step: TourStep): "verified" | "partly" | "none" {
  if (step.checks.length === 0) return "none";
  return step.checks.every((c) => c.label === "verified")
    ? "verified"
    : "partly";
}

export function TourCard({
  run,
  activeIndex,
  onOpenStep,
  onStop,
  onClose,
}: Props) {
  const tour = run.tour;
  const sentences = tour?.steps.flatMap((s) => s.checks) ?? [];
  const verified = sentences.filter((c) => c.label === "verified").length;
  const name = slugify(run.topic) || "tour";

  return (
    <section
      aria-label={`Tour: ${run.topic}`}
      className="animate-in flex flex-col gap-3 rounded-2xl border border-border-subtle bg-base p-4"
    >
      <div className="flex items-start gap-2.5">
        <Route
          size={17}
          className="mt-0.5 shrink-0 text-accent-purple"
          aria-hidden="true"
        />
        <div className="min-w-0 flex-1">
          <h2 className="text-[15px] font-semibold leading-snug">
            Tour: {run.topic}
          </h2>
          <p
            className="mt-0.5 flex items-center gap-1.5 text-xs text-text-secondary"
            aria-live="polite"
          >
            {run.running ? (
              <>
                <Loader2 size={12} className="animate-spin" />
                {run.status}
              </>
            ) : tour ? (
              `${tour.steps.length} stops in reading order`
            ) : null}
          </p>
        </div>
        {run.running ? (
          <button
            type="button"
            onClick={onStop}
            className="btn-secondary min-h-[30px] rounded-lg px-2.5 text-xs"
          >
            <Square size={11} fill="currentColor" aria-hidden="true" /> Stop
          </button>
        ) : (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close the tour"
            className="icon-btn h-8 w-8"
          >
            <X size={16} />
          </button>
        )}
      </div>

      {run.error && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger/5 px-3 py-2.5 text-sm"
        >
          {run.error}
        </p>
      )}
      {run.notices.map((notice) => (
        <p
          key={notice}
          className="rounded-xl border border-warning/30 bg-warning/5 px-3 py-2.5 text-sm text-text-soft"
        >
          {notice}
        </p>
      ))}

      {tour && tour.overview && (
        <p className="text-[14.5px] leading-relaxed text-text-soft">
          <NoteText
            text={tour.overview}
            onCite={(file, start, end) => {
              const index = tour.steps.findIndex(
                (s) => s.file === file && s.start <= start && start <= s.end,
              );
              if (index >= 0) onOpenStep(index, { start, end });
            }}
          />
        </p>
      )}

      {tour && (
        <ol className="flex flex-col">
          {tour.steps.map((step, i) => {
            const state = stepState(step);
            const last = i === tour.steps.length - 1;
            return (
              <li
                key={`${step.file}:${step.start}`}
                className={cn(
                  "relative flex gap-3 rounded-xl px-2 py-2.5",
                  activeIndex === i && "bg-muted/60",
                )}
              >
                {!last && (
                  <span
                    aria-hidden="true"
                    className="absolute bottom-[-10px] left-[22px] top-[38px] w-px bg-border-default"
                  />
                )}
                <span
                  aria-hidden="true"
                  className={cn(
                    "relative z-[1] mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-xs font-semibold",
                    activeIndex === i
                      ? "border-lure bg-[#2a2410] text-lure"
                      : "border-accent-purple/60 bg-pill text-pill-ink",
                  )}
                >
                  {i + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <button
                    type="button"
                    onClick={() => onOpenStep(i)}
                    className="flex w-full min-w-0 flex-wrap items-baseline gap-x-2 gap-y-0.5 rounded-md text-left hover:underline hover:decoration-border-strong hover:underline-offset-4"
                    aria-label={`Stop ${i + 1}: ${step.symbol}, ${step.kind} in ${step.file} line ${step.start}. Show the code.`}
                  >
                    <code className="min-w-0 break-all font-mono text-[13.5px] font-medium text-text-primary">
                      {step.symbol}
                    </code>
                    <span className="text-xs text-text-secondary">
                      {step.kind}
                    </span>
                    <span className="min-w-0 break-all font-mono text-xs text-text-secondary">
                      {step.file}:{step.start}
                    </span>
                  </button>
                  {step.note ? (
                    <p className="mt-1 text-[14px] leading-relaxed text-text-soft">
                      {state !== "none" && (
                        <span
                          className={cn(
                            "mr-1.5 inline-block h-2 w-2 rounded-full align-middle",
                            state === "verified" ? "bg-success" : "bg-warning",
                          )}
                          title={
                            state === "verified"
                              ? "Every sentence verified against the code"
                              : "Some sentences only weakly supported"
                          }
                        />
                      )}
                      <NoteText
                        text={step.note}
                        onCite={(_, start, end) =>
                          onOpenStep(i, { start, end })
                        }
                      />
                    </p>
                  ) : step.summary ? (
                    <p className="mt-1 text-[13.5px] italic leading-relaxed text-text-secondary">
                      {step.summary}
                    </p>
                  ) : tour.written ? (
                    <p className="mt-1 text-[13px] text-text-secondary">
                      No note could be verified for this stop: read the code.
                    </p>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {tour && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border-subtle pt-3">
          <p className="min-w-0 flex-1 text-xs text-text-secondary">
            {tour.written
              ? sentences.length > 0
                ? `${verified} of ${sentences.length} note sentences verified${
                    tour.dropped
                      ? ` · ${tour.dropped} left out because the code didn't support them`
                      : ""
                  }`
                : "No note could be verified against the code."
              : "The reading path, without notes."}
            {run.usage &&
              (run.usage.cached_answer
                ? " · from the cache, no tokens used"
                : ` · ${(run.usage.prompt_tokens + run.usage.completion_tokens).toLocaleString()} tokens`)}
          </p>
          <button
            type="button"
            onClick={() =>
              downloadText(
                `${name}.tour`,
                `${JSON.stringify(tour.codetour, null, 2)}\n`,
                "application/json",
              )
            }
            className="btn-secondary min-h-[32px] rounded-lg px-2.5 text-xs"
            title="A tour file for VS Code's CodeTour extension: put it in the repository's .tours folder"
          >
            <Download size={13} aria-hidden="true" /> CodeTour
          </button>
          <button
            type="button"
            onClick={() => downloadText(`${name}.md`, tour.markdown)}
            className="btn-secondary min-h-[32px] rounded-lg px-2.5 text-xs"
            title="The tour as Markdown, with links to the code"
          >
            <Download size={13} aria-hidden="true" /> Markdown
          </button>
        </div>
      )}
    </section>
  );
}
