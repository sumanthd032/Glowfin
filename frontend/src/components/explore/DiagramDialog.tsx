// A diagram in a large dialog: the call flow of one definition, or the map of the main modules.
// Choosing a box closes the dialog and opens that code in the side panel.

import { lazy, Suspense, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Copy, Loader2 } from "lucide-react";

import { api } from "../../lib/api";
import type { Diagram, DiagramNode } from "../../lib/types";
import { Dialog } from "../ui/Dialog";
// The layout library is only downloaded when a diagram is first shown.
const DiagramView = lazy(() =>
  import("./DiagramView").then((m) => ({ default: m.DiagramView })),
);

export type DiagramRequest =
  | { kind: "calls"; file: string; line: number; label: string }
  | { kind: "modules"; path: string };

interface Props {
  repoId: string;
  request: DiagramRequest | null;
  onClose: () => void;
  onOpen: (node: DiagramNode, diagram: Diagram) => void;
}

/** What the colours of a call flow mean. */
function Drawing() {
  return (
    <div className="flex items-center gap-2 py-16 text-sm text-text-secondary">
      <Loader2 size={16} className="animate-spin" /> Drawing from the index
    </div>
  );
}

function CallFlowLegend() {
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

function CopyMermaid({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(t);
  }, [copied]);
  return (
    <button
      type="button"
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => setCopied(true));
      }}
      className="btn-secondary min-h-[32px] rounded-lg px-2.5 text-xs"
      title="Copy the diagram as Mermaid, which GitHub renders in Markdown"
    >
      {copied ? <Check size={13} /> : <Copy size={13} />}
      {copied ? "Copied" : "Copy as Mermaid"}
    </button>
  );
}

export function DiagramDialog({ repoId, request, onClose, onOpen }: Props) {
  const diagram = useQuery({
    queryKey: ["diagram", repoId, request],
    queryFn: () =>
      request?.kind === "calls"
        ? api.callDiagram(repoId, request.file, request.line)
        : api.moduleDiagram(repoId, request?.path ?? ""),
    enabled: Boolean(request),
    staleTime: 60_000,
    retry: false,
  });

  const title =
    diagram.data?.title ??
    (request?.kind === "calls"
      ? `Call flow of ${request.label}`
      : "Module map");
  const description =
    request?.kind === "calls"
      ? "What calls it and what it calls, two levels down, straight from the index (no LLM). Choose a box to read its code."
      : "The most central files and how they depend on each other; thicker arrows carry more calls. Choose a file to read it.";

  return (
    <Dialog
      open={Boolean(request)}
      onClose={onClose}
      title={title}
      description={description}
      className="max-w-6xl"
    >
      {diagram.isLoading && <Drawing />}
      {diagram.isError && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger/5 px-4 py-3 text-sm"
        >
          {diagram.error.message}
        </p>
      )}
      {diagram.data && (
        <div className="flex flex-col gap-3">
          <Suspense fallback={<Drawing />}>
            <DiagramView
              diagram={diagram.data}
              onOpen={(node) => onOpen(node, diagram.data)}
            />
          </Suspense>
          <div className="flex flex-wrap items-start gap-3">
            <div className="flex min-w-0 flex-1 flex-col gap-1.5">
              {diagram.data.kind === "calls" && <CallFlowLegend />}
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
            </div>
            <CopyMermaid text={diagram.data.mermaid} />
          </div>
        </div>
      )}
    </Dialog>
  );
}
