// Where a brief starts and where it continues: ask a question, check a statement or (when
// starting) tour a feature, with an optional focus on one definition and Deep search. Enter
// sends, Shift Enter starts a new line; while an answer streams in, the button stops it.

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Crosshair,
  Loader2,
  ScanSearch,
  Square,
  X,
} from "lucide-react";

import { useSettings } from "../../hooks/useSettings";
import type { FocusChoice } from "../../lib/types";
import { cn } from "../../lib/utils";
import { FocusPicker } from "./FocusPicker";

export type BriefMode = "ask" | "check" | "tour";

const MODES: Record<
  BriefMode,
  {
    tab: string;
    send: string;
    placeholder: (repo: string) => string;
    max: number;
  }
> = {
  ask: {
    tab: "Ask a question",
    send: "Write the brief",
    placeholder: () =>
      "Ask about the code, e.g. what happens when a request times out",
    max: 8000,
  },
  check: {
    tab: "Check a statement",
    send: "Check it",
    placeholder: () =>
      "Paste a statement from the docs, a pull request or a chatbot",
    max: 2000,
  },
  tour: {
    tab: "Tour a feature",
    send: "Start the tour",
    placeholder: () =>
      "Name a feature or a flow, e.g. how a request is authenticated",
    max: 500,
  },
};

interface Props {
  id: string;
  repoId: string;
  repoName: string;
  variant: "start" | "followup";
  modes: BriefMode[];
  mode: BriefMode;
  onMode: (mode: BriefMode) => void;
  onSend: (text: string, mode: BriefMode) => void;
  onStop?: () => void;
  streaming?: boolean;
  working?: boolean;
  deep: boolean;
  onDeep: (deep: boolean) => void;
  focus: FocusChoice | null;
  onFocus: (focus: FocusChoice | null) => void;
  /** More ways to keep going, under the box (follow-ups). */
  extras?: ReactNode;
  autoFocus?: boolean;
}

export function BriefInput({
  id,
  repoId,
  repoName,
  variant,
  modes,
  mode,
  onMode,
  onSend,
  onStop,
  streaming,
  working,
  deep,
  onDeep,
  focus,
  onFocus,
  extras,
  autoFocus,
}: Props) {
  const settings = useSettings();
  const [text, setText] = useState("");
  const [picking, setPicking] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const start = variant === "start";

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 280)}px`;
  }, [text]);

  useEffect(() => {
    if (autoFocus) area.current?.focus();
  }, [autoFocus]);

  const busy = Boolean(streaming || working);
  const canSend = text.trim().length > 0 && !busy;
  const ready = settings.data?.llm_ready ?? true;
  const model = settings.data?.generation.llm_model;

  function send() {
    if (!canSend) return;
    onSend(text.trim(), mode);
    setText("");
  }

  const modeTabs = modes.length > 1 && (
    <div
      role="radiogroup"
      aria-label="What to do"
      className={cn("flex flex-wrap gap-1", start ? "text-sm" : "text-[13px]")}
    >
      {modes.map((m) => (
        <button
          key={m}
          type="button"
          role="radio"
          aria-checked={mode === m}
          onClick={() => {
            onMode(m);
            area.current?.focus();
          }}
          className={cn(
            "rounded-lg px-3 transition-colors",
            start ? "min-h-[34px]" : "min-h-[30px]",
            mode === m
              ? "bg-muted text-text-primary"
              : "text-text-secondary hover:bg-muted/60 hover:text-text-primary",
          )}
        >
          {MODES[m].tab}
        </button>
      ))}
    </div>
  );

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
      className={cn(
        "flex flex-col gap-3",
        !start && "rounded-[10px] border border-border-subtle bg-base p-4",
      )}
    >
      {!start && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label htmlFor={id} className="text-[13px] text-text-secondary">
            Keep digging
          </label>
          {modeTabs}
        </div>
      )}
      {start && modeTabs}

      <div
        className={cn(
          "relative flex flex-col gap-2 rounded-[10px] border bg-void transition-colors focus-within:border-accent-purple/80",
          start ? "border-border-default p-3" : "border-border-default p-2.5",
        )}
      >
        {focus && mode === "ask" && (
          <span className="inline-flex max-w-full items-center gap-1.5 self-start rounded-md bg-pill py-1 pl-2 pr-1 text-xs text-pill-ink">
            <Crosshair size={13} aria-hidden="true" />
            <span className="truncate">
              Focused on <code className="font-mono">{focus.label}</code>
            </span>
            <button
              type="button"
              onClick={() => onFocus(null)}
              aria-label={`Stop focusing on ${focus.label}`}
              className="flex h-5 w-5 shrink-0 items-center justify-center rounded hover:bg-white/10"
            >
              <X size={12} />
            </button>
          </span>
        )}
        <div className="flex items-end gap-2">
          <label htmlFor={id} className="sr-only">
            {mode === "ask" ? `Ask about ${repoName}` : MODES[mode].tab}
          </label>
          <textarea
            id={id}
            ref={area}
            rows={start ? 3 : 1}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                send();
              }
            }}
            placeholder={
              start
                ? MODES[mode].placeholder(repoName)
                : mode === "ask"
                  ? "Ask a follow-up about these lines"
                  : MODES[mode].placeholder(repoName)
            }
            maxLength={MODES[mode].max}
            className={cn(
              "max-h-[280px] min-w-0 flex-1 resize-none bg-transparent px-1 leading-normal text-text-primary outline-none placeholder:text-text-muted",
              start ? "py-1 text-[17px]" : "py-1.5 text-[15px]",
            )}
          />
          {!start &&
            (streaming && onStop ? (
              <button
                type="button"
                onClick={onStop}
                className="btn-secondary min-h-[38px] shrink-0 rounded-lg px-3"
                title="Stop (Esc)"
              >
                <Square size={12} fill="currentColor" aria-hidden="true" /> Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!canSend}
                className="btn-primary min-h-[38px] shrink-0 rounded-lg px-4"
              >
                {working && <Loader2 size={15} className="animate-spin" />}
                {mode === "ask" ? "Ask" : "Check"}
              </button>
            ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {mode === "ask" && (
            <div className="relative">
              <button
                type="button"
                onClick={() => setPicking((p) => !p)}
                aria-expanded={picking}
                className="inline-flex min-h-[30px] items-center gap-1.5 rounded-md px-2 text-[13px] text-text-secondary transition-colors hover:bg-muted hover:text-text-primary"
              >
                <Crosshair size={14} aria-hidden="true" />
                Focus on a definition
              </button>
              {picking && (
                <FocusPicker
                  repoId={repoId}
                  placement={start ? "below" : "above"}
                  onClose={() => setPicking(false)}
                  onPick={(f) => {
                    onFocus(f);
                    setPicking(false);
                    area.current?.focus();
                  }}
                />
              )}
            </div>
          )}
          {mode === "ask" && (
            <button
              type="button"
              aria-pressed={deep}
              onClick={() => onDeep(!deep)}
              title="Search wider and read twice as much code (about twice the tokens)"
              className={cn(
                "inline-flex min-h-[30px] items-center gap-1.5 rounded-md px-2 text-[13px] transition-colors",
                deep
                  ? "bg-accent-purple/15 text-text-primary"
                  : "text-text-secondary hover:bg-muted hover:text-text-primary",
              )}
            >
              <ScanSearch size={14} aria-hidden="true" />
              Deep search{deep ? " on" : ""}
            </button>
          )}
          <div className="flex-1" />
          {model && (
            <Link
              to="/settings#model"
              title={
                ready
                  ? "Change the model in Settings"
                  : "Set up a model in Settings"
              }
              className={cn(
                "hidden max-w-[14rem] truncate rounded-md px-2 py-1.5 text-[13px] hover:bg-muted sm:block",
                ready ? "text-text-secondary" : "text-[#f0b860]",
              )}
            >
              {ready ? model.split("/").pop() : "Set up a model"}
            </Link>
          )}
          {start && (
            <button
              type="submit"
              disabled={!canSend}
              className="btn-primary min-h-[38px] rounded-lg"
            >
              {working ? <Loader2 size={15} className="animate-spin" /> : null}
              {MODES[mode].send}
              {!working && <ArrowRight size={15} aria-hidden="true" />}
            </button>
          )}
        </div>
      </div>
      {extras}
    </form>
  );
}
