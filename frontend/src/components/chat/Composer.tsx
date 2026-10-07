// Where questions are written: a growing text box, "+" to focus the answer on a function or
// class, Deep search, the model in use, and send (or stop while an answer streams in). Enter
// sends, Shift Enter starts a new line. In check mode the text is fact-checked instead, and in
// tour mode it names the feature a code tour walks through.

import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUp,
  Crosshair,
  Loader2,
  Plus,
  Route,
  ScanSearch,
  ShieldCheck,
  Square,
  X,
} from "lucide-react";

import { useSettings } from "../../hooks/useSettings";
import { api } from "../../lib/api";
import type { Focus, SymbolHit } from "../../lib/types";
import { cn } from "../../lib/utils";

export type ComposerMode = "ask" | "check" | "tour";

const MODE_TEXT: Record<
  ComposerMode,
  {
    label: string;
    placeholder: (repo: string) => string;
    send: string;
    max: number;
  }
> = {
  ask: {
    label: "Ask about the repository",
    placeholder: (repo) => `Ask anything about ${repo}`,
    send: "Send",
    max: 8000,
  },
  check: {
    label: "Statement to check",
    placeholder: () => "Paste a statement from the docs, a PR or a chatbot",
    send: "Check",
    max: 2000,
  },
  tour: {
    label: "Feature to tour",
    placeholder: () =>
      "Name a feature or flow, e.g. how a request is authenticated",
    send: "Start the tour",
    max: 500,
  },
};

export interface FocusChoice extends Focus {
  /** What to call it in the chip: a definition's name or `file:line`. */
  label: string;
}

interface Props {
  repoId: string;
  repoName: string;
  onSend: (text: string) => void;
  onStop?: () => void;
  streaming?: boolean;
  disabled?: boolean;
  deep: boolean;
  onDeep: (deep: boolean) => void;
  focus: FocusChoice | null;
  onFocus: (focus: FocusChoice | null) => void;
  mode?: ComposerMode;
  /** Leave check or tour mode (back to asking). */
  onExitMode?: () => void;
  /** A fact-check or tour is being made. */
  working?: boolean;
  placeholder?: string;
  rows?: number;
}

function FocusPicker({
  repoId,
  onPick,
  onClose,
}: {
  repoId: string;
  onPick: (focus: FocusChoice) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 150);
    return () => clearTimeout(t);
  }, [query]);
  useEffect(() => setActive(0), [debounced]);
  useEffect(() => {
    function onPointer(event: PointerEvent) {
      if (!box.current?.contains(event.target as Node)) onClose();
    }
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [onClose]);

  const results = useQuery({
    queryKey: ["symbols", repoId, debounced],
    queryFn: () => api.findSymbols(repoId, debounced),
    enabled: debounced.length > 0,
    placeholderData: (previous) => previous,
  });
  const hits: SymbolHit[] = debounced ? (results.data ?? []) : [];

  function pick(hit: SymbolHit) {
    onPick({ file: hit.file, line: hit.start, label: hit.name });
  }

  return (
    <div
      ref={box}
      className="animate-in absolute bottom-full left-0 z-30 mb-2 w-[min(28rem,calc(100vw-3rem))] rounded-2xl border border-border-default bg-elevated p-2 shadow-xl shadow-black/40"
    >
      <label
        htmlFor="focus-search"
        className="block px-2 pb-2 pt-1 text-xs text-text-secondary"
      >
        Focus the answer on a function, class or method
      </label>
      <input
        id="focus-search"
        autoFocus
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            onClose();
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((i) => Math.min(i + 1, hits.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((i) => Math.max(i - 1, 0));
          } else if (e.key === "Enter") {
            e.preventDefault();
            if (hits[active]) pick(hits[active]);
          }
        }}
        role="combobox"
        aria-expanded={hits.length > 0}
        aria-controls="focus-results"
        aria-activedescendant={hits[active] ? `focus-hit-${active}` : undefined}
        placeholder="Type a name, e.g. handle_request"
        spellCheck={false}
        autoComplete="off"
        className="field rounded-xl font-mono"
      />
      <ul
        id="focus-results"
        role="listbox"
        aria-label="Definitions"
        className="mt-1 max-h-64 overflow-y-auto"
      >
        {hits.map((hit, i) => (
          <li
            key={`${hit.file}:${hit.start}:${hit.name}`}
            id={`focus-hit-${i}`}
            role="option"
            aria-selected={i === active}
            onMouseEnter={() => setActive(i)}
            onClick={() => pick(hit)}
            className={cn(
              "cursor-pointer rounded-xl px-2.5 py-2",
              i === active ? "bg-muted" : "",
            )}
          >
            <span className="flex items-baseline gap-2">
              <span className="truncate font-mono text-[13px] text-text-primary">
                {hit.name}
              </span>
              <span className="shrink-0 text-xs text-text-secondary">
                {hit.kind}
              </span>
            </span>
            <span className="block truncate font-mono text-xs text-text-secondary">
              {hit.file}:{hit.start}
            </span>
          </li>
        ))}
        {debounced && results.isSuccess && hits.length === 0 && (
          <li className="px-2.5 py-3 text-sm text-text-secondary">
            No definition by that name.
          </li>
        )}
      </ul>
    </div>
  );
}

export function Composer({
  repoId,
  repoName,
  onSend,
  onStop,
  streaming,
  disabled,
  deep,
  onDeep,
  focus,
  onFocus,
  mode = "ask",
  onExitMode,
  working,
  placeholder,
  rows = 1,
}: Props) {
  const settings = useSettings();
  const [text, setText] = useState("");
  const [picking, setPicking] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [text]);

  const busy = streaming || working;
  const canSend = text.trim().length > 0 && !disabled && !busy;

  function send() {
    if (!canSend) return;
    onSend(text.trim());
    setText("");
  }

  const model = settings.data?.generation.llm_model;
  const ready = settings.data?.llm_ready ?? true;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
      className="relative"
    >
      <label htmlFor="composer" className="sr-only">
        {mode === "ask" ? `Ask about ${repoName}` : MODE_TEXT[mode].label}
      </label>
      <div className="flex flex-col gap-2 rounded-[26px] border border-border-default bg-elevated py-3 pl-[18px] pr-3 transition-colors focus-within:border-border-strong">
        {(focus || mode !== "ask") && (
          <div className="flex flex-wrap gap-1.5">
            {mode === "check" && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-success/10 py-1 pl-2.5 pr-1 text-xs text-[#7ee2a0]">
                <ShieldCheck size={13} aria-hidden="true" />
                Checking a statement against the code
                <button
                  type="button"
                  onClick={onExitMode}
                  aria-label="Ask a question instead"
                  className="flex h-5 w-5 items-center justify-center rounded-full hover:bg-white/10"
                >
                  <X size={12} />
                </button>
              </span>
            )}
            {mode === "tour" && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-pill py-1 pl-2.5 pr-1 text-xs text-pill-ink">
                <Route size={13} aria-hidden="true" />
                Touring a feature, stop by stop
                <button
                  type="button"
                  onClick={onExitMode}
                  aria-label="Ask a question instead"
                  className="flex h-5 w-5 items-center justify-center rounded-full hover:bg-white/10"
                >
                  <X size={12} />
                </button>
              </span>
            )}
            {focus && mode === "ask" && (
              <span className="inline-flex max-w-full items-center gap-1.5 rounded-full bg-pill py-1 pl-2.5 pr-1 text-xs text-pill-ink">
                <Crosshair size={13} aria-hidden="true" />
                <span className="truncate">
                  Focused on <code className="font-mono">{focus.label}</code>
                </span>
                <button
                  type="button"
                  onClick={() => onFocus(null)}
                  aria-label={`Stop focusing on ${focus.label}`}
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full hover:bg-white/10"
                >
                  <X size={12} />
                </button>
              </span>
            )}
          </div>
        )}
        <textarea
          id="composer"
          ref={area}
          rows={rows}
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
            mode === "ask"
              ? (placeholder ?? MODE_TEXT.ask.placeholder(repoName))
              : MODE_TEXT[mode].placeholder(repoName)
          }
          maxLength={MODE_TEXT[mode].max}
          className="max-h-[240px] w-full resize-none bg-transparent py-1 text-[16px] leading-normal text-text-primary outline-none placeholder:text-text-muted"
        />
        <div className="flex items-center gap-1.5">
          {mode === "ask" && (
            <div className="relative">
              <button
                type="button"
                onClick={() => setPicking((p) => !p)}
                aria-label="Focus on a function or class"
                aria-expanded={picking}
                title="Focus on a function or class"
                className="flex h-9 w-9 items-center justify-center rounded-full border border-border-default text-text-soft transition-colors hover:border-border-strong hover:text-text-primary"
              >
                <Plus size={16} />
              </button>
              {picking && (
                <FocusPicker
                  repoId={repoId}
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
                "flex min-h-[36px] items-center gap-1.5 rounded-full border px-3 text-[13px] transition-colors",
                deep
                  ? "border-accent-purple/70 bg-accent-purple/15 text-text-primary"
                  : "border-border-default text-text-soft hover:border-border-strong hover:text-text-primary",
              )}
            >
              <ScanSearch size={14} aria-hidden="true" />
              Deep search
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
                "hidden max-w-[14rem] truncate rounded-full px-2.5 py-2 text-[13px] hover:bg-muted sm:block",
                ready ? "text-text-secondary" : "text-[#f0b860]",
              )}
            >
              {ready ? model.split("/").pop() : "Set up a model"}
            </Link>
          )}
          {streaming && onStop ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop the answer (Esc)"
              title="Stop (Esc)"
              className="flex h-9 w-9 items-center justify-center rounded-full bg-text-primary text-text-inverse"
            >
              <Square size={13} fill="currentColor" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!canSend}
              aria-label={MODE_TEXT[mode].send}
              title={mode === "ask" ? undefined : MODE_TEXT[mode].send}
              className="flex h-9 w-9 items-center justify-center rounded-full bg-text-primary text-text-inverse transition-opacity disabled:opacity-30"
            >
              {working ? (
                <Loader2 size={16} className="animate-spin" />
              ) : (
                <ArrowUp size={17} strokeWidth={2.4} />
              )}
            </button>
          )}
        </div>
      </div>
    </form>
  );
}
