// Map: the module map (the most central files and what they use) or the call flow of one
// definition (what calls it, what it calls), drawn from the index with no LLM. Choosing a box
// opens its code in the drawer, with what it uses and what uses it under the code.

import { lazy, Suspense, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { useLocation, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Check, Copy, Crosshair, Loader2, X } from "lucide-react";

import { FocusPicker } from "../components/briefs/FocusPicker";
import type { CodeSpan } from "../components/code/CodePanel";
import { useRepo } from "../hooks/useRepos";
import { api } from "../lib/api";
import type { MapNav } from "../lib/nav";
import type { Diagram, DiagramNode, FocusChoice } from "../lib/types";
import { cn, copyText } from "../lib/utils";
import { useShell } from "../state/shell";

// The layout library is only downloaded when a diagram is first shown.
const DiagramView = lazy(() =>
  import("../components/explore/DiagramView").then((m) => ({
    default: m.DiagramView,
  })),
);

function Drawing() {
  return (
    <div className="flex h-full items-center justify-center gap-2 text-sm text-text-secondary">
      <Loader2 size={16} className="animate-spin" /> Drawing from the index
    </div>
  );
}

function spansOf(diagram: Diagram): CodeSpan[] {
  return diagram.nodes.map((n) => ({
    key: n.id,
    file: n.file,
    start: n.start,
    end: diagram.kind === "calls" ? Math.min(n.end, n.start + 30) : n.start,
    symbol: diagram.kind === "calls" && n.kind !== "file" ? n.name : null,
  }));
}

function noteOf(diagram: Diagram) {
  const names = (ids: string[]) =>
    ids
      .map((id) => diagram.nodes.find((n) => n.id === id)?.name ?? id)
      .join(", ");
  return (span: CodeSpan): ReactNode => {
    const node = diagram.nodes.find((n) => n.id === span.key);
    if (!node) return null;
    const into = diagram.edges
      .filter((e) => e.target === node.id)
      .map((e) => e.source);
    const out = diagram.edges
      .filter((e) => e.source === node.id)
      .map((e) => e.target);
    const modules = diagram.kind === "modules";
    const role = modules
      ? "File"
      : node.role === "focus"
        ? "The definition the diagram is about"
        : node.role === "caller"
          ? "Calls it"
          : "Called on the way";
    return (
      <div className="flex flex-col gap-1.5 rounded-[10px] border border-border-subtle bg-void p-3 text-[13px] leading-relaxed">
        <p className="text-xs text-text-secondary">
          {diagram.title} · {role}
        </p>
        {into.length > 0 && (
          <p className="text-text-soft">
            {modules ? "Used by" : "Called by"}{" "}
            <span className="font-mono text-[12.5px]">{names(into)}</span>
          </p>
        )}
        {out.length > 0 && (
          <p className="text-text-soft">
            {modules ? "Uses" : "Calls"}{" "}
            <span className="font-mono text-[12.5px]">{names(out)}</span>
          </p>
        )}
      </div>
    );
  };
}

function Legend() {
  const item = (fill: string, stroke: string, label: string) => (
    <span className="inline-flex items-center gap-1.5">
      <span
        className="inline-block h-3 w-4 rounded-[4px] border"
        style={{ background: fill, borderColor: stroke }}
        aria-hidden="true"
      />
      {label}
    </span>
  );
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-secondary">
      {item("#10233F", "#4C7DFF", "Calls it")}
      {item("#2B2150", "#8B7CFF", "This definition")}
      {item("#161B22", "#3D444D", "What it calls")}
    </div>
  );
}

export function MapPage() {
  const { repoId } = useParams<{ repoId: string }>();
  return <MapView key={repoId} repoId={repoId as string} />;
}

function MapView({ repoId }: { repoId: string }) {
  const location = useLocation();
  const nav = (location.state ?? null) as MapNav | null;
  const { data: repo } = useRepo(repoId);
  const { openDrawer, drawer } = useShell();
  const [kind, setKind] = useState<"modules" | "calls">(
    nav?.calls ? "calls" : "modules",
  );
  const [target, setTarget] = useState<FocusChoice | null>(nav?.calls ?? null);
  const [picking, setPicking] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (nav?.calls) {
      setKind("calls");
      setTarget(nav.calls);
    }
  }, [nav?.calls]);

  const ready = repo?.status === "ready";
  const diagram = useQuery({
    queryKey: ["diagram", repoId, kind, kind === "calls" ? target : null],
    queryFn: () =>
      kind === "calls" && target
        ? api.callDiagram(repoId, target.file, target.line)
        : api.moduleDiagram(repoId),
    enabled: ready && (kind === "modules" || Boolean(target)),
    staleTime: 60_000,
    retry: false,
  });

  const open = (node: DiagramNode, drawn: Diagram) =>
    openDrawer({
      source: `diagram-${drawn.title}`,
      spans: spansOf(drawn),
      index: Math.max(
        0,
        drawn.nodes.findIndex((n) => n.id === node.id),
      ),
      noun: drawn.kind === "modules" ? "File" : "Code",
      note: noteOf(drawn),
    });

  const activeId =
    drawer && diagram.data && drawer.source === `diagram-${diagram.data.title}`
      ? (drawer.spans[drawer.index]?.key ?? null)
      : null;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="mx-auto flex w-full max-w-[1400px] flex-wrap items-center gap-x-4 gap-y-3 px-4 pb-3 pt-5 sm:px-6">
        <div>
          <h1 className="text-[22px] font-semibold leading-tight">
            {kind === "modules"
              ? "Module map"
              : (diagram.data?.title ?? "Call flow")}
          </h1>
          <p className="mt-1 text-[13px] text-text-secondary">
            {kind === "modules"
              ? "The most central files and how they depend on each other. Thicker arrows carry more calls."
              : "What calls it and what it calls, two levels deep. Drawn from the index, no LLM."}
          </p>
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <div
            role="radiogroup"
            aria-label="Diagram"
            className="flex gap-1 text-[13px]"
          >
            {(
              [
                ["modules", "Module map"],
                ["calls", "Call flow"],
              ] as const
            ).map(([k, label]) => (
              <button
                key={k}
                type="button"
                role="radio"
                aria-checked={kind === k}
                onClick={() => {
                  setKind(k);
                  if (k === "calls" && !target) setPicking(true);
                }}
                className={cn(
                  "min-h-[34px] rounded-lg px-3 transition-colors",
                  kind === k
                    ? "bg-muted text-text-primary"
                    : "text-text-secondary hover:bg-muted/60 hover:text-text-primary",
                )}
              >
                {label}
              </button>
            ))}
          </div>
          {kind === "calls" && (
            <div className="relative">
              <button
                type="button"
                onClick={() => setPicking((p) => !p)}
                aria-expanded={picking}
                className="btn-secondary min-h-[34px] max-w-[22rem] rounded-lg px-3 text-[13px]"
              >
                <Crosshair size={14} aria-hidden="true" />
                <span className="truncate">
                  {target ? (
                    <>
                      Of <code className="font-mono">{target.label}</code>
                    </>
                  ) : (
                    "Choose a definition"
                  )}
                </span>
              </button>
              {picking && (
                <div className="absolute right-0 top-0">
                  <FocusPicker
                    repoId={repoId}
                    placement="below"
                    onClose={() => setPicking(false)}
                    onPick={(f) => {
                      setTarget(f);
                      setPicking(false);
                    }}
                  />
                </div>
              )}
            </div>
          )}
          {diagram.data && (
            <button
              type="button"
              onClick={async () => {
                if (await copyText(diagram.data.mermaid)) {
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1600);
                }
              }}
              className="btn-secondary min-h-[34px] rounded-lg px-3 text-[13px]"
              title="Copy as Mermaid, which GitHub renders in Markdown"
            >
              {copied ? (
                <Check size={14} aria-hidden="true" />
              ) : (
                <Copy size={14} aria-hidden="true" />
              )}
              {copied ? "Copied" : "Copy as Mermaid"}
            </button>
          )}
        </div>
      </div>

      <div className="mx-auto flex min-h-0 w-full max-w-[1400px] flex-1 flex-col gap-3 px-4 pb-5 sm:px-6">
        <div className="min-h-[420px] flex-1">
          {!ready ? (
            <p className="py-16 text-center text-sm text-text-secondary">
              The map is drawn once the repository is indexed.
            </p>
          ) : kind === "calls" && !target ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 rounded-[10px] border border-dashed border-border-default text-center">
              <p className="text-sm text-text-soft">
                Choose a function or method to see what calls it and what it
                calls.
              </p>
              <button
                type="button"
                onClick={() => setPicking(true)}
                className="btn-secondary min-h-[34px] rounded-lg text-[13px]"
              >
                <Crosshair size={14} aria-hidden="true" /> Choose a definition
              </button>
            </div>
          ) : diagram.isLoading ? (
            <Drawing />
          ) : diagram.isError ? (
            <p
              role="alert"
              className="rounded-[10px] border border-danger/30 bg-danger/5 px-4 py-3 text-sm"
            >
              {diagram.error.message}
            </p>
          ) : diagram.data ? (
            <Suspense fallback={<Drawing />}>
              <DiagramView
                diagram={diagram.data}
                onOpen={(node) => open(node, diagram.data)}
                activeId={activeId}
                fill
              />
            </Suspense>
          ) : null}
        </div>
        {diagram.data && (
          <div className="flex flex-wrap items-start gap-x-6 gap-y-2">
            {diagram.data.kind === "calls" && <Legend />}
            {diagram.data.notes.map((note) => (
              <p key={note} className="text-xs text-text-secondary">
                {note.split(/(`[^`]+`)/).map((part, i) =>
                  part.startsWith("`") ? (
                    <code key={i} className="font-mono">
                      {part.slice(1, -1)}
                    </code>
                  ) : (
                    part
                  ),
                )}
              </p>
            ))}
            {kind === "calls" && target && (
              <button
                type="button"
                onClick={() => {
                  setTarget(null);
                  setKind("modules");
                }}
                className="ml-auto inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary"
              >
                <X size={12} aria-hidden="true" /> Back to the module map
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
