// A diagram drawn from the index: boxes for functions (or files), arrows for calls (or
// dependencies). Call flows run left to right; module maps top to bottom, users above what they
// use. Click a box, or press Enter on it, to open its code; drag the background to pan.

import { useLayoutEffect, useMemo, useRef, useState } from "react";
import dagre from "@dagrejs/dagre";
import { Maximize2, Minus, Plus } from "lucide-react";

import type { Diagram, DiagramNode } from "../../lib/types";
import { cn } from "../../lib/utils";

interface Props {
  diagram: Diagram;
  onOpen: (node: DiagramNode) => void;
  /** The node whose code is open, outlined in the lure colour. */
  activeId?: string | null;
  /** Fill the parent's height (a page) instead of a dialog's share of the screen. */
  fill?: boolean;
}

interface PlacedNode {
  node: DiagramNode;
  x: number;
  y: number;
  w: number;
  h: number;
  label: string;
  sub: string;
}

interface PlacedEdge {
  key: string;
  source: string;
  target: string;
  count: number;
  path: string;
  mid: { x: number; y: number };
}

interface Layout {
  width: number;
  height: number;
  nodes: PlacedNode[];
  edges: PlacedEdge[];
}

// Character widths of the node fonts (JetBrains Mono at 12.5px and 11px).
const NAME_CHAR = 7.6;
const SUB_CHAR = 6.7;
// Fitting never shrinks text below this; a wider diagram scrolls (or zoom out by hand).
const MIN_FIT = 0.7;

const NODE_STYLE: Record<
  DiagramNode["role"],
  { fill: string; stroke: string; width: number }
> = {
  focus: { fill: "#2B2150", stroke: "#8B7CFF", width: 2 },
  caller: { fill: "#10233F", stroke: "#4C7DFF", width: 1.25 },
  callee: { fill: "#161B22", stroke: "#3D444D", width: 1.25 },
  module: { fill: "#161B22", stroke: "#3D444D", width: 1.25 },
};

const EDGE_INTO_FOCUS = "#4C7DFF";
const EDGE_FROM_FOCUS = "#8B7CFF";
const EDGE_OTHER = "#6E7681";

function fit(text: string, chars: number): string {
  return text.length <= chars ? text : `${text.slice(0, chars - 1)}…`;
}

function shortPath(path: string): string {
  if (path.length <= 34) return path;
  return `…/${path.split("/").slice(-2).join("/")}`;
}

/** A smooth path through dagre's edge points. */
function curve(points: { x: number; y: number }[]): string {
  if (points.length === 0) return "";
  let d = `M${points[0].x},${points[0].y}`;
  for (let i = 1; i < points.length - 1; i += 1) {
    const p = points[i];
    const next = points[i + 1];
    d += ` Q${p.x},${p.y} ${(p.x + next.x) / 2},${(p.y + next.y) / 2}`;
  }
  const last = points[points.length - 1];
  return `${d} L${last.x},${last.y}`;
}

function layout(diagram: Diagram): Layout {
  const modules = diagram.kind === "modules";
  const g = new dagre.graphlib.Graph();
  g.setGraph({
    rankdir: modules ? "TB" : "LR",
    nodesep: modules ? 22 : 16,
    ranksep: modules ? 46 : 64,
    marginx: 16,
    marginy: 16,
  });
  g.setDefaultEdgeLabel(() => ({}));

  const text = new Map<string, { label: string; sub: string }>();
  for (const node of diagram.nodes) {
    const cut = node.file.lastIndexOf("/");
    const label = fit(modules ? node.file.slice(cut + 1) : node.name, 38);
    const sub = modules
      ? shortPath(cut > 0 ? `${node.file.slice(0, cut)}/` : "./")
      : `${shortPath(node.file)}:${node.start}`;
    const w = Math.round(
      Math.min(
        330,
        Math.max(110, label.length * NAME_CHAR, sub.length * SUB_CHAR) + 28,
      ),
    );
    text.set(node.id, { label, sub });
    g.setNode(node.id, { width: w, height: 50 });
  }
  for (const edge of diagram.edges) {
    g.setEdge(edge.source, edge.target, { weight: edge.count, minlen: 1 });
  }
  dagre.layout(g);

  const nodes: PlacedNode[] = diagram.nodes.map((node) => {
    const n = g.node(node.id);
    const t = text.get(node.id) as { label: string; sub: string };
    return { node, x: n.x, y: n.y, w: n.width, h: n.height, ...t };
  });
  const edges: PlacedEdge[] = diagram.edges.map((edge) => {
    const points = g.edge(edge.source, edge.target)?.points ?? [];
    const mid = points[Math.floor(points.length / 2)] ?? { x: 0, y: 0 };
    return {
      key: `${edge.source}-${edge.target}`,
      source: edge.source,
      target: edge.target,
      count: edge.count,
      path: curve(points),
      mid,
    };
  });
  const graph = g.graph();
  return {
    width: Math.ceil(graph.width ?? 0),
    height: Math.ceil(graph.height ?? 0),
    nodes,
    edges,
  };
}

export function DiagramView({ diagram, onOpen, activeId, fill }: Props) {
  const placed = useMemo(() => layout(diagram), [diagram]);
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [zoom, setZoom] = useState<number | null>(null); // null: fit the width
  const [hovered, setHovered] = useState<string | null>(null);
  const [focused, setFocused] = useState<string | null>(null);
  const markerBase = useRef(`arrow${Math.random().toString(36).slice(2, 8)}`);

  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setWidth(el.clientWidth));
    observer.observe(el);
    setWidth(el.clientWidth);
    return () => observer.disconnect();
  }, []);

  const fitScale =
    width > 0 && placed.width > 0
      ? Math.max(MIN_FIT, Math.min(1, (width - 2) / placed.width))
      : 1;
  const drag = useRef<{
    x: number;
    y: number;
    left: number;
    top: number;
  } | null>(null);
  const scale = zoom ?? fitScale;
  const focusId = diagram.nodes.find((n) => n.role === "focus")?.id;
  const lit = hovered ?? focused;

  function edgeColour(source: string, target: string): string {
    if (diagram.kind === "modules") return EDGE_OTHER;
    if (target === focusId) return EDGE_INTO_FOCUS;
    if (source === focusId) return EDGE_FROM_FOCUS;
    return EDGE_OTHER;
  }

  const colours = [EDGE_INTO_FOCUS, EDGE_FROM_FOCUS, EDGE_OTHER];
  const marker = (colour: string) =>
    `${markerBase.current}-${colours.indexOf(colour)}`;

  return (
    <div className={cn("relative", fill && "h-full")}>
      <div
        ref={box}
        className={cn(
          "cursor-grab overflow-auto rounded-[10px] border border-[#1c2128] bg-void active:cursor-grabbing",
          fill ? "h-full" : "max-h-[min(62vh,640px)]",
        )}
        onPointerDown={(event) => {
          const el = box.current;
          if (!el || event.button !== 0) return;
          if ((event.target as Element).closest("[role=button]")) return;
          const { offsetX, offsetY } = event.nativeEvent;
          // Leave the scrollbars to the browser.
          if (
            event.target === el &&
            (offsetX >= el.clientWidth || offsetY >= el.clientHeight)
          )
            return;
          drag.current = {
            x: event.clientX,
            y: event.clientY,
            left: el.scrollLeft,
            top: el.scrollTop,
          };
          el.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          const el = box.current;
          const start = drag.current;
          if (!el || !start) return;
          el.scrollLeft = start.left - (event.clientX - start.x);
          el.scrollTop = start.top - (event.clientY - start.y);
        }}
        onPointerUp={() => {
          drag.current = null;
        }}
        onPointerCancel={() => {
          drag.current = null;
        }}
      >
        <svg
          role="group"
          aria-label={diagram.title}
          width={Math.max(1, placed.width * scale)}
          height={Math.max(1, placed.height * scale)}
          viewBox={`0 0 ${placed.width} ${placed.height}`}
          className="block"
        >
          <defs>
            {colours.map((colour) => (
              <marker
                key={colour}
                id={marker(colour)}
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M0,0 L10,5 L0,10 z" fill={colour} />
              </marker>
            ))}
          </defs>

          {placed.edges.map((e) => {
            const colour = edgeColour(e.source, e.target);
            const touching = lit === e.source || lit === e.target;
            const dim = lit !== null && !touching;
            const thickness =
              diagram.kind === "modules"
                ? Math.min(3.5, 1 + Math.log2(e.count) * 0.6)
                : 1.4;
            return (
              <g key={e.key} opacity={dim ? 0.18 : 1}>
                <path
                  d={e.path}
                  fill="none"
                  stroke={colour}
                  strokeWidth={touching ? thickness + 0.8 : thickness}
                  markerEnd={`url(#${marker(colour)})`}
                />
                {diagram.kind === "calls" && e.count > 1 && (
                  <g transform={`translate(${e.mid.x},${e.mid.y})`}>
                    <rect
                      x={-13}
                      y={-9}
                      width={26}
                      height={18}
                      rx={9}
                      fill="#0B0F14"
                      stroke="#30363D"
                    />
                    <text
                      textAnchor="middle"
                      y={4}
                      fontSize={10.5}
                      fill="#C9D1D9"
                      className="font-mono"
                    >
                      ×{e.count}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {placed.nodes.map((p) => {
            const style = NODE_STYLE[p.node.role];
            const active = p.node.id === activeId;
            const keyboard = p.node.id === focused;
            const dim =
              lit !== null &&
              lit !== p.node.id &&
              !diagram.edges.some(
                (e) =>
                  (e.source === lit && e.target === p.node.id) ||
                  (e.target === lit && e.source === p.node.id),
              );
            const where = `${p.node.file}${diagram.kind === "calls" ? ` line ${p.node.start}` : ""}`;
            return (
              <g
                key={p.node.id}
                role="button"
                tabIndex={0}
                aria-label={`${p.node.name}, ${p.node.kind}, ${where}. Open its code.`}
                transform={`translate(${p.x - p.w / 2},${p.y - p.h / 2})`}
                opacity={dim ? 0.45 : 1}
                className="cursor-pointer outline-none"
                onClick={() => onOpen(p.node)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    onOpen(p.node);
                  }
                }}
                onMouseEnter={() => setHovered(p.node.id)}
                onMouseLeave={() => setHovered(null)}
                onFocus={() => setFocused(p.node.id)}
                onBlur={() => setFocused(null)}
              >
                <title>{`${p.node.name} (${p.node.kind})\n${p.node.file}:${p.node.start}`}</title>
                <rect
                  width={p.w}
                  height={p.h}
                  rx={10}
                  fill={style.fill}
                  stroke={
                    active || keyboard
                      ? "#FFD45C"
                      : hovered === p.node.id
                        ? "#8B949E"
                        : style.stroke
                  }
                  strokeWidth={active || keyboard ? 2 : style.width}
                />
                <text
                  x={14}
                  y={p.sub ? 21 : p.h / 2 + 4.5}
                  fontSize={12.5}
                  fontWeight={p.node.role === "focus" ? 600 : 500}
                  fill="#E6EDF3"
                  className="font-mono"
                >
                  {p.label}
                </text>
                {p.sub && (
                  <text
                    x={14}
                    y={37}
                    fontSize={11}
                    fill="#9198A1"
                    className="font-mono"
                  >
                    {p.sub}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      <div className="absolute bottom-3 right-3 flex shadow-lg shadow-black/40 gap-1 rounded-lg border border-border-subtle bg-elevated/90 p-0.5 backdrop-blur">
        <button
          type="button"
          onClick={() => setZoom(Math.max(0.3, scale / 1.25))}
          aria-label="Zoom out"
          title="Zoom out"
          className="icon-btn h-7 w-7"
        >
          <Minus size={14} />
        </button>
        <button
          type="button"
          onClick={() => setZoom(null)}
          aria-label="Fit to the window"
          title="Fit to the window"
          className={cn(
            "icon-btn h-7 w-7",
            zoom === null && "text-text-primary",
          )}
        >
          <Maximize2 size={13} />
        </button>
        <button
          type="button"
          onClick={() => setZoom(Math.min(2.5, scale * 1.25))}
          aria-label="Zoom in"
          title="Zoom in"
          className="icon-btn h-7 w-7"
        >
          <Plus size={14} />
        </button>
      </div>
    </div>
  );
}
