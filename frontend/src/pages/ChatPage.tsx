// The chat: a new conversation (starters, fact-checks, code tours and the module map) or a saved
// one, with answers streaming in, and the cited code beside them. Routes: /r/:repoId and
// /r/:repoId/c/:conversationId.

import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ChevronDown,
  Compass,
  Download,
  FileWarning,
  FolderGit2,
  Loader2,
  Network,
  Plus,
  RefreshCw,
  Route,
  ShieldCheck,
} from "lucide-react";

import { AssistantMessage } from "../components/chat/AssistantMessage";
import { CodePanel, type CodeSpan } from "../components/chat/CodePanel";
import {
  Composer,
  type ComposerMode,
  type FocusChoice,
} from "../components/chat/Composer";
import {
  DiagramDialog,
  type DiagramRequest,
} from "../components/explore/DiagramDialog";
import {
  NoteText,
  TourCard,
  type TourRun,
} from "../components/explore/TourCard";
import { GlowfinMark } from "../components/GlowfinMark";
import { RepoStatusDot } from "../components/shell/Sidebar";
import { SidebarToggle } from "../components/shell/SidebarToggle";
import { Menu } from "../components/ui/Menu";
import { useConversation } from "../hooks/useConversations";
import { useMediaQuery } from "../hooks/useMediaQuery";
import { useRepo, useRepos } from "../hooks/useRepos";
import { useShortcuts } from "../hooks/useShortcuts";
import { USAGE_KEY } from "../hooks/useSettings";
import { streamSSE } from "../hooks/useSSE";
import {
  fromStored,
  splitSentences,
  type NumberedCitation,
} from "../lib/answer";
import { api, endpoints, errorMessage } from "../lib/api";
import { indexPercent, shortSha } from "../lib/repos";
import { readPref, writePref } from "../lib/storage";
import type {
  CheckResult,
  Diagram,
  DiagramNode,
  Grounding,
  Repo,
  StoredMessage,
  Tour,
  Usage,
} from "../lib/types";
import { cn, downloadText, formatEta, slugify } from "../lib/utils";
import { useChatStreams, type LiveTurn } from "../state/chatStreams";
import { useShell } from "../state/shell";

const ORIENTATION_PROMPT =
  "Give me a tour of this repository: what it does, how the code is organised, the main entry " +
  "points, and where a new contributor should start reading.";

interface PanelState {
  /** What the spans come from (an answer, a check, a tour, a diagram), to mark the open one. */
  source: string;
  spans: CodeSpan[];
  index: number;
  noun: string;
  /** What the code shown is evidence for, under it. */
  note?: (span: CodeSpan) => ReactNode;
}

const CITATION_IN_NOTE = /\[([^[\]\s:]+):(\d+)(?:-(\d+))?\]/g;

const normal = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, "");

// --- Top bar --------------------------------------------------------------------------------

function RepoSwitcher({ repo }: { repo: Repo }) {
  const navigate = useNavigate();
  const repos = useRepos();
  const { openDialog } = useShell();
  const sha = shortSha(repo);
  return (
    <Menu
      align="left"
      items={[
        ...(repos.data ?? []).map((r) => ({
          label: r.name,
          icon: <RepoStatusDot repo={r} />,
          onSelect: () => navigate(`/r/${r.id}`),
        })),
        {
          label: "Add repository",
          icon: <Plus size={14} />,
          onSelect: () => openDialog("add-repo"),
        },
        {
          label: "Manage repositories",
          icon: <FolderGit2 size={14} />,
          onSelect: () => navigate("/repos"),
        },
      ]}
      trigger={(props) => (
        <button
          {...props}
          type="button"
          className="flex min-h-[38px] min-w-0 items-center gap-2 rounded-xl px-3 text-[16px] font-medium text-text-primary hover:bg-muted/60"
        >
          <span className="truncate">{repo.name}</span>
          {sha && (
            <span className="font-mono text-xs font-normal text-text-secondary">
              {sha}
            </span>
          )}
          <ChevronDown
            size={14}
            className="shrink-0 text-text-secondary"
            aria-hidden="true"
          />
        </button>
      )}
    />
  );
}

function TopBar({
  repo,
  conversationId,
  title,
}: {
  repo: Repo | undefined;
  conversationId?: string;
  title?: string;
}) {
  const [exporting, setExporting] = useState(false);
  return (
    <div className="flex min-h-[58px] items-center gap-1.5 px-3 py-2.5 sm:px-4">
      <SidebarToggle />
      {repo ? <RepoSwitcher repo={repo} /> : <span className="h-9" />}
      <div className="flex-1" />
      {repo && conversationId && (
        <button
          type="button"
          disabled={exporting}
          onClick={async () => {
            setExporting(true);
            try {
              const text = await api.exportConversation(
                repo.id,
                conversationId,
              );
              downloadText(`${slugify(title ?? "conversation")}.md`, text);
            } finally {
              setExporting(false);
            }
          }}
          title="Download this conversation as Markdown, citations linked to the code"
          className="btn-secondary min-h-[36px] rounded-xl px-3 text-[13px]"
        >
          <Download size={14} aria-hidden="true" />
          Export
        </button>
      )}
    </div>
  );
}

// --- Repository not ready -------------------------------------------------------------------

function NotReady({ repo }: { repo: Repo }) {
  const queryClient = useQueryClient();
  const reindex = useMutation({
    mutationFn: () => api.reindexRepo(repo.id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["repo", repo.id] });
      void queryClient.invalidateQueries({ queryKey: ["repos"] });
    },
  });
  if (repo.status === "error") {
    return (
      <div className="mx-auto flex max-w-lg flex-col items-center gap-3 px-6 py-16 text-center">
        <AlertTriangle size={32} className="text-danger" aria-hidden="true" />
        <h1 className="text-xl font-medium">Indexing {repo.name} failed</h1>
        <p className="break-words text-sm text-text-secondary">
          {repo.error ?? "Unknown error."}
        </p>
        <button
          type="button"
          onClick={() => reindex.mutate()}
          disabled={reindex.isPending}
          className="btn-primary mt-2"
        >
          {reindex.isPending ? (
            <Loader2 size={15} className="animate-spin" />
          ) : (
            <RefreshCw size={15} />
          )}
          Try again
        </button>
        {reindex.isError && (
          <p className="text-sm text-danger">{reindex.error.message}</p>
        )}
      </div>
    );
  }
  const p = repo.progress;
  const percent = indexPercent(repo);
  const eta = formatEta(p?.eta_seconds);
  return (
    <div className="mx-auto flex w-full max-w-lg flex-col items-center gap-4 px-6 py-16 text-center">
      <GlowfinMark size={48} />
      <h1 className="font-display text-2xl font-medium tracking-tight">
        Indexing {repo.name}
      </h1>
      <p className="text-sm text-text-secondary">
        Glowfin reads every file once, splits the code into functions and
        classes, and builds a search index on this computer. You can ask
        questions as soon as it's done.
      </p>
      <div className="w-full" role="status" aria-live="polite">
        <div className="mb-2 flex justify-between gap-3 text-[13px]">
          <span className="truncate text-text-soft">
            {p?.message ?? "Waiting to start"}
          </span>
          <span className="shrink-0 text-text-secondary">
            {percent !== null ? `${percent}%` : ""}
            {eta ? ` · ${eta}` : ""}
          </span>
        </div>
        <div
          className="h-1.5 overflow-hidden rounded-full bg-border-subtle"
          role="progressbar"
          aria-label="Indexing progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent ?? undefined}
        >
          <div
            className={cn(
              "h-full rounded-full bg-accent-grad transition-all duration-500",
              percent === null && "w-1/3 animate-pulse",
            )}
            style={
              percent !== null
                ? { width: `${Math.max(percent, 3)}%` }
                : undefined
            }
          />
        </div>
      </div>
    </div>
  );
}

// --- Fact-check result ----------------------------------------------------------------------

const CHECK_STYLE: Record<
  CheckResult["status"],
  { title: string; className: string }
> = {
  supported: {
    title: "Supported by the code",
    className: "border-[#1f4d2e] bg-[#12261a]",
  },
  contradicted: {
    title: "Contradicted by the code",
    className: "border-[#5c1f1c] bg-[#2a1211]",
  },
  stale: {
    title: "Names something that isn't in the code",
    className: "border-[#5c1f1c] bg-[#2a1211]",
  },
  not_found: {
    title: "Couldn't be settled from the code",
    className: "border-[#4d3d14] bg-[#261f0d]",
  },
};

function CheckCard({
  statement,
  result,
  onShowCode,
}: {
  statement: string;
  result: CheckResult;
  onShowCode: () => void;
}) {
  const style = CHECK_STYLE[result.status];
  return (
    <div
      className={cn(
        "animate-in flex flex-col gap-2 rounded-2xl border p-4",
        style.className,
      )}
      role="status"
    >
      <p className="flex items-center gap-2 text-sm font-semibold">
        <ShieldCheck size={16} aria-hidden="true" /> {style.title}
      </p>
      <blockquote className="border-l-2 border-white/20 pl-3 text-sm text-text-soft">
        {statement}
      </blockquote>
      {result.reason && (
        <p className="text-sm leading-relaxed text-text-primary">
          {result.reason}
        </p>
      )}
      {result.suggestion && (
        <p className="text-sm text-text-soft">
          Did you mean{" "}
          <code className="rounded bg-muted px-1 font-mono">
            {result.suggestion}
          </code>
          ?
        </p>
      )}
      {result.code_file && result.code_start && (
        <button
          type="button"
          onClick={onShowCode}
          className="btn-secondary min-h-[32px] self-start rounded-lg text-xs"
        >
          Show the code: {result.code_file}:{result.code_start}
          {result.code_end && result.code_end !== result.code_start
            ? `-${result.code_end}`
            : ""}
        </button>
      )}
    </div>
  );
}

// --- Notes under the code panel --------------------------------------------------------------

function CheckDot({ label }: { label: string }) {
  return (
    <span
      className={cn(
        "mr-1.5 inline-block h-2 w-2 rounded-full align-middle",
        label === "verified" && "bg-success",
        label === "weak" && "bg-warning",
        label === "unsupported" && "bg-danger",
      )}
      title={
        label === "verified"
          ? "Verified"
          : label === "weak"
            ? "Weak support"
            : "Unsupported"
      }
    />
  );
}

function NoteBox({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-xl border border-border-subtle bg-void p-3 text-[13px] leading-relaxed">
      {children}
    </div>
  );
}

/** Under a citation: the answer's sentences that cite it, with their checks. */
function answerNote(content: string, grounding: Grounding | null) {
  return (span: CodeSpan): ReactNode => {
    const citing = splitSentences(content).filter((s) =>
      s.keys.includes(span.key),
    );
    if (citing.length === 0) return null;
    const checks = grounding?.sentences ?? [];
    return (
      <NoteBox>
        <p className="text-xs text-text-secondary">
          {citing.length === 1
            ? "Cited for"
            : `Cited for ${citing.length} sentences`}
        </p>
        {citing.map((s, i) => {
          const label = checks.find(
            (c) => normal(c.text) === normal(s.plain),
          )?.label;
          return (
            <p key={i} className="text-text-soft">
              {label && <CheckDot label={label} />}
              {s.plain.replace(/`/g, "")}
            </p>
          );
        })}
      </NoteBox>
    );
  };
}

/** The stops of a tour as panel spans: each highlights the lines its note cites (else its head). */
function tourSpans(
  tour: Tour,
  index: number,
  cited?: { start: number; end: number },
): CodeSpan[] {
  return tour.steps.map((step, i) => {
    let start = step.start;
    let end = Math.min(
      step.end,
      step.start + Math.max(0, step.lines.length - 1),
    );
    const ranges = [...step.note.matchAll(CITATION_IN_NOTE)]
      .filter((m) => m[1] === step.file)
      .map((m) => [Number(m[2]), Number(m[3] ?? m[2])]);
    if (ranges.length > 0) {
      start = Math.min(...ranges.map((r) => r[0]));
      end = Math.max(...ranges.map((r) => r[1]));
    }
    if (i === index && cited) ({ start, end } = cited);
    return {
      key: `stop-${i}`,
      file: step.file,
      start,
      end,
      symbol: step.symbol,
    };
  });
}

function tourNote(tour: Tour) {
  return (span: CodeSpan): ReactNode => {
    const i = Number(span.key.replace("stop-", ""));
    const step = tour.steps[i];
    if (!step) return null;
    return (
      <NoteBox>
        <p className="text-xs text-text-secondary">
          Stop {i + 1} of {tour.steps.length}: {step.kind}{" "}
          <code className="font-mono">{step.symbol}</code>
        </p>
        {step.checks.length > 0 ? (
          step.checks.map((c, k) => (
            <p key={k} className="text-text-soft">
              <CheckDot label={c.label} />
              <NoteText text={c.text} />
            </p>
          ))
        ) : (
          <p className="text-text-secondary">
            {step.summary || "No note could be verified for this stop."}
          </p>
        )}
      </NoteBox>
    );
  };
}

/** The boxes of a diagram as panel spans (a call-flow box highlights its definition's head). */
function diagramSpans(diagram: Diagram): CodeSpan[] {
  return diagram.nodes.map((n) => ({
    key: n.id,
    file: n.file,
    start: n.start,
    end: diagram.kind === "calls" ? Math.min(n.end, n.start + 30) : n.start,
    symbol: diagram.kind === "calls" && n.kind !== "file" ? n.name : null,
  }));
}

function diagramNote(diagram: Diagram) {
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
      <NoteBox>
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
      </NoteBox>
    );
  };
}

function ToolChip({
  icon,
  label,
  title,
  pressed,
  onClick,
}: {
  icon: ReactNode;
  label: string;
  title: string;
  pressed?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={pressed}
      title={title}
      className={cn(
        "inline-flex min-h-[36px] items-center gap-2 rounded-full border px-3.5 text-[13px] transition-colors",
        pressed
          ? "border-accent-purple/70 bg-accent-purple/15 text-text-primary"
          : "border-border-subtle text-text-soft hover:border-border-default hover:bg-base hover:text-text-primary",
      )}
    >
      {icon}
      {label}
    </button>
  );
}

// --- The page -------------------------------------------------------------------------------

export function ChatPage() {
  const { repoId } = useParams<{ repoId: string }>();
  return <Chat key={repoId} repoId={repoId as string} />;
}

function Chat({ repoId }: { repoId: string }) {
  const { conversationId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();
  const { narrow } = useShell();
  const panelOverlays = useMediaQuery("(max-width: 1279px)");
  const repoQuery = useRepo(repoId);
  const repo = repoQuery.data;
  const conversation = useConversation(repoId, conversationId);
  const { turns, start, stop } = useChatStreams();

  const [deep, setDeepState] = useState<boolean>(() => readPref("deep", false));
  const setDeep = (value: boolean) => {
    setDeepState(value);
    writePref("deep", value);
  };
  const [focus, setFocus] = useState<FocusChoice | null>(null);
  const [panel, setPanel] = useState<PanelState | null>(null);
  const [startedId, setStartedId] = useState<string | null>(null);
  const [mode, setMode] = useState<ComposerMode>("ask");
  const [tourRun, setTourRun] = useState<TourRun | null>(null);
  const tourAbort = useRef<AbortController | null>(null);
  const [diagram, setDiagram] = useState<DiagramRequest | null>(null);
  const queryClient = useQueryClient();
  const [check, setCheck] = useState<{
    statement: string;
    result: CheckResult;
  } | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const stick = useRef(true);

  const runCheck = useMutation({
    mutationFn: (statement: string) => api.check(repoId, statement),
    onSuccess: (result, statement) => setCheck({ statement, result }),
  });

  const startTour = useCallback(
    (topic: string) => {
      tourAbort.current?.abort();
      const controller = new AbortController();
      tourAbort.current = controller;
      setPanel(null);
      setTourRun({
        topic,
        status: "Searching the code",
        running: true,
        tour: null,
        error: null,
        notices: [],
        usage: null,
      });
      const update = (change: (run: TourRun) => TourRun) =>
        setTourRun((run) =>
          run && tourAbort.current === controller ? change(run) : run,
        );
      streamSSE(endpoints.tour(repoId), {
        method: "POST",
        body: { topic },
        signal: controller.signal,
        onEvent: ({ event, data }) => {
          const d = data as Record<string, unknown>;
          if (event === "status")
            update((r) => ({ ...r, status: String(d.message ?? r.status) }));
          else if (event === "notice")
            update((r) => ({
              ...r,
              notices: [...r.notices, String(d.message)],
            }));
          else if (event === "usage")
            update((r) => ({ ...r, usage: d as unknown as Usage }));
          else if (event === "error")
            update((r) => ({ ...r, error: String(d.message) }));
          else if (event === "tour")
            update((r) => ({ ...r, tour: d as unknown as Tour }));
        },
      })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          const text = error instanceof Error ? error.message : String(error);
          update((r) => ({
            ...r,
            error: errorMessage(text, "The tour couldn't be made."),
          }));
        })
        .finally(() => {
          update((r) => ({ ...r, running: false }));
          void queryClient.invalidateQueries({ queryKey: USAGE_KEY });
        });
    },
    [repoId, queryClient],
  );

  // A tour still being made stops when the page goes away.
  useEffect(() => () => tourAbort.current?.abort(), []);

  const suggestions = useQuery({
    queryKey: ["suggestions", repoId],
    queryFn: () => api.suggestions(repoId),
    enabled: repo?.status === "ready" && !conversationId,
    staleTime: 10 * 60_000,
  });

  // The live turn shown on this page.
  const started = turns.find((t) => t.id === startedId);
  const live: LiveTurn | undefined = conversationId
    ? turns.find((t) => t.conversationId === conversationId)
    : started && !started.conversationId
      ? started
      : undefined;

  // A new chat gets its id from the server's first event: move to its address.
  useEffect(() => {
    if (!conversationId && started?.conversationId) {
      navigate(`/r/${repoId}/c/${started.conversationId}`, { replace: true });
      setStartedId(null);
    }
  }, [conversationId, started?.conversationId, navigate, repoId]);

  // Leaving a conversation closes its code panel and fact-check.
  useEffect(() => {
    setPanel(null);
    setCheck(null);
    stick.current = true;
  }, [conversationId]);

  const saved = useMemo(
    () => conversation.data?.messages ?? [],
    [conversation.data],
  );
  const shown = live ? saved.slice(0, live.baseCount) : saved;
  const streaming = Boolean(live?.answer.streaming);

  // Follow the answer as it streams in, unless the reader scrolled up.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [
    shown.length,
    live?.answer.content,
    live?.answer.steps.length,
    live?.answer.error,
    conversation.dataUpdatedAt,
  ]);

  const ask = useCallback(
    (text: string) => {
      if (!repo) return;
      stick.current = true;
      const id = start({
        repoId,
        conversationId: conversationId ?? null,
        question: text,
        deep,
        baseCount: conversationId ? saved.length : 0,
        focus: focus ? { file: focus.file, line: focus.line } : null,
      });
      if (!conversationId) setStartedId(id);
      setFocus(null);
    },
    [repo, start, repoId, conversationId, deep, saved.length, focus],
  );

  /** What the composer sends: a question, or a statement to check, or a feature to tour. */
  const send = useCallback(
    (text: string) => {
      if (!repo) return;
      if (mode === "check" && !conversationId) {
        setCheck(null);
        runCheck.mutate(text);
      } else if (mode === "tour" && !conversationId) {
        startTour(text);
      } else {
        ask(text);
      }
    },
    [repo, mode, conversationId, runCheck, startTour, ask],
  );

  /** A starter question: always asked, whatever mode the composer is in. */
  const askStarter = (text: string) => {
    setMode("ask");
    setCheck(null);
    ask(text);
  };

  const toggleMode = (next: ComposerMode) => {
    setMode(mode === next ? "ask" : next);
    setCheck(null);
    document.getElementById("composer")?.focus();
  };

  const regenerate = useCallback(
    (withDeep?: boolean) => {
      const useDeep = withDeep ?? deep;
      if (!conversationId) {
        // A new chat that failed before the server saved it: ask again from scratch.
        if (started) {
          const id = start({
            repoId,
            conversationId: null,
            question: started.question,
            deep: useDeep,
            baseCount: 0,
            focus: started.focus,
          });
          setStartedId(id);
        }
        return;
      }
      const last = saved[saved.length - 1];
      const question = [...saved].reverse().find((m) => m.role === "user");
      if (!question) return;
      stick.current = true;
      start({
        repoId,
        conversationId,
        question: question.content,
        deep: useDeep,
        regenerate: true,
        baseCount: last?.role === "assistant" ? saved.length - 1 : saved.length,
      });
    },
    [conversationId, deep, repoId, saved, start, started],
  );

  const openPanel = useCallback(
    (source: string, content: string, grounding: Grounding | null) =>
      (numbered: NumberedCitation[], key: string) => {
        const index = numbered.findIndex((c) => c.key === key);
        setPanel((current) =>
          current &&
          current.source === source &&
          current.spans[current.index]?.key === key
            ? null
            : {
                source,
                spans: numbered,
                index: Math.max(0, index),
                noun: "Citation",
                note: answerNote(content, grounding),
              },
        );
      },
    [],
  );

  useShortcuts([
    {
      keys: "escape",
      inFields: true,
      handler: () => {
        if (panel) setPanel(null);
        else if (live?.answer.streaming) stop(live.id);
        else return false;
      },
    },
    {
      keys: "[",
      handler: () => {
        if (!panel) return false;
        setPanel({
          ...panel,
          index: (panel.index - 1 + panel.spans.length) % panel.spans.length,
        });
      },
    },
    {
      keys: "]",
      handler: () => {
        if (!panel) return false;
        setPanel({ ...panel, index: (panel.index + 1) % panel.spans.length });
      },
    },
  ]);

  // --- states before the chat ---------------------------------------------------------------

  if (repoQuery.isError) {
    return (
      <>
        <TopBar repo={undefined} />
        <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-6 py-20 text-center">
          <FolderGit2
            size={32}
            className="text-text-secondary"
            aria-hidden="true"
          />
          <h1 className="text-xl font-medium">
            This repository isn't in Glowfin
          </h1>
          <p className="text-sm text-text-secondary">
            It may have been removed.
          </p>
          <Link to="/repos" className="btn-secondary mt-2">
            See your repositories
          </Link>
        </div>
      </>
    );
  }
  if (!repo) {
    return (
      <>
        <TopBar repo={undefined} />
        <div className="flex flex-1 items-center justify-center">
          <Loader2
            size={22}
            className="animate-spin text-text-secondary"
            aria-label="Loading"
          />
        </div>
      </>
    );
  }
  if (repo.status !== "ready") {
    return (
      <>
        <TopBar repo={repo} />
        <div className="flex-1 overflow-y-auto">
          <NotReady repo={repo} />
        </div>
      </>
    );
  }

  const composer = (
    <Composer
      repoId={repoId}
      repoName={repo.name}
      onSend={send}
      onStop={live ? () => stop(live.id) : undefined}
      streaming={streaming}
      deep={deep}
      onDeep={setDeep}
      focus={focus}
      onFocus={setFocus}
      mode={conversationId ? "ask" : mode}
      onExitMode={() => {
        setMode("ask");
        setCheck(null);
      }}
      working={runCheck.isPending || Boolean(tourRun?.running)}
      rows={conversationId || live ? 1 : 2}
    />
  );

  const codePanel = panel && (
    <CodePanel
      repoId={repoId}
      spans={panel.spans}
      index={panel.index}
      noun={panel.noun}
      onIndex={(index) => setPanel({ ...panel, index })}
      onClose={() => setPanel(null)}
      onAskAbout={(span) => {
        setMode("ask");
        setFocus({
          file: span.file,
          line: span.start,
          label: span.symbol ?? `${span.file}:${span.start}`,
        });
        if (narrow) setPanel(null);
        document.getElementById("composer")?.focus();
      }}
      onCallFlow={(span) =>
        setDiagram({
          kind: "calls",
          file: span.file,
          line: span.start,
          label: span.symbol ?? `${span.file}:${span.start}`,
        })
      }
      note={panel.note}
    />
  );

  const isNew = !conversationId && !live;

  return (
    <div className="flex min-h-0 flex-1">
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          repo={repo}
          conversationId={conversationId}
          title={conversation.data?.title}
        />

        {isNew ? (
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 sm:px-6">
            <div className="m-auto flex w-full flex-col items-center gap-7 py-10">
              <div className="flex flex-col items-center gap-2.5 text-center">
                <GlowfinMark size={48} />
                <h1 className="font-display text-[28px] font-medium leading-tight tracking-tight sm:text-[34px]">
                  What do you want to know about {repo.name}?
                </h1>
                <p className="text-sm text-text-secondary">
                  {repo.num_files.toLocaleString()} files indexed
                  {shortSha(repo) && (
                    <>
                      {" "}
                      at <span className="font-mono">{shortSha(repo)}</span>
                    </>
                  )}{" "}
                  · every answer cites the exact lines
                </p>
              </div>
              <div className="flex w-full max-w-[720px] flex-col gap-3">
                {composer}
                <div className="flex flex-wrap justify-center gap-2">
                  <ToolChip
                    icon={<Route size={14} aria-hidden="true" />}
                    label="Tour a feature"
                    title="A reading path through the code behind a feature, stop by stop"
                    pressed={mode === "tour"}
                    onClick={() => toggleMode("tour")}
                  />
                  <ToolChip
                    icon={<Network size={14} aria-hidden="true" />}
                    label="Map the code"
                    title="The main modules and how they depend on each other"
                    onClick={() => setDiagram({ kind: "modules", path: "" })}
                  />
                  <ToolChip
                    icon={<ShieldCheck size={14} aria-hidden="true" />}
                    label="Check a statement"
                    title="Paste any claim and verify it against the code"
                    pressed={mode === "check"}
                    onClick={() => toggleMode("check")}
                  />
                  <ToolChip
                    icon={<FileWarning size={14} aria-hidden="true" />}
                    label="Find stale docs"
                    title="Check the README and docs against the code"
                    onClick={() => navigate(`/r/${repoId}/drift`)}
                  />
                </div>
              </div>
              {tourRun && (
                <div className="w-full max-w-[720px]">
                  <TourCard
                    run={tourRun}
                    activeIndex={panel?.source === "tour" ? panel.index : null}
                    onOpenStep={(index, cited) => {
                      const tour = tourRun.tour;
                      if (!tour) return;
                      setPanel({
                        source: "tour",
                        spans: tourSpans(tour, index, cited),
                        index,
                        noun: "Stop",
                        note: tourNote(tour),
                      });
                    }}
                    onStop={() => {
                      tourAbort.current?.abort();
                      tourAbort.current = null;
                      setTourRun(null);
                    }}
                    onClose={() => {
                      setTourRun(null);
                      if (panel?.source === "tour") setPanel(null);
                    }}
                  />
                </div>
              )}
              {runCheck.isError && (
                <p
                  role="alert"
                  className="w-full max-w-[720px] rounded-xl border border-danger/30 bg-danger/5 px-4 py-3 text-sm"
                >
                  {runCheck.error.message}
                </p>
              )}
              {check && (
                <div className="w-full max-w-[720px]">
                  <CheckCard
                    statement={check.statement}
                    result={check.result}
                    onShowCode={() =>
                      setPanel({
                        source: "check",
                        spans: [
                          {
                            key: "check",
                            file: check.result.code_file as string,
                            start: check.result.code_start as number,
                            end:
                              check.result.code_end ??
                              (check.result.code_start as number),
                            symbol: check.result.code_symbol,
                          },
                        ],
                        index: 0,
                        noun: "Code",
                      })
                    }
                  />
                </div>
              )}
              <div className="grid w-full max-w-[720px] gap-2.5 sm:grid-cols-2">
                <Starter
                  icon={<Compass size={15} aria-hidden="true" />}
                  title="Get oriented"
                  detail="What it does, how it's organised and where to start reading"
                  onClick={() => askStarter(ORIENTATION_PROMPT)}
                />
                {(suggestions.data ?? []).map((s) => (
                  <Starter
                    key={s.prompt}
                    title={s.title}
                    detail={s.detail}
                    onClick={() => askStarter(s.prompt)}
                    code
                  />
                ))}
              </div>
            </div>
          </div>
        ) : (
          <>
            <div
              ref={scroller}
              onScroll={(e) => {
                const el = e.currentTarget;
                stick.current =
                  el.scrollHeight - el.scrollTop - el.clientHeight < 80;
              }}
              className="min-h-0 flex-1 overflow-y-auto"
            >
              <div className="mx-auto flex w-full max-w-[760px] flex-col gap-7 px-4 pb-6 pt-2 sm:px-6">
                {conversation.isLoading && !live && (
                  <div className="flex justify-center py-10">
                    <Loader2
                      size={20}
                      className="animate-spin text-text-secondary"
                      aria-label="Loading"
                    />
                  </div>
                )}
                {conversation.isError && !live && (
                  <div className="flex flex-col items-center gap-3 py-16 text-center">
                    <p className="text-text-soft">
                      This conversation doesn't exist any more.
                    </p>
                    <Link to={`/r/${repoId}`} className="btn-secondary">
                      Start a new chat
                    </Link>
                  </div>
                )}
                <SavedMessages
                  messages={shown}
                  repo={repo}
                  conversationId={conversationId ?? null}
                  regenerate={live ? undefined : regenerate}
                  panel={panel}
                  openPanel={openPanel}
                />
                {live && (
                  <>
                    {!live.regenerate && (
                      <UserBubble
                        text={live.question}
                        focus={live.focus?.file}
                      />
                    )}
                    <AssistantMessage
                      answer={live.answer}
                      repo={repo}
                      conversationId={live.conversationId}
                      isLast
                      activeKey={
                        panel?.source === `live-${live.id}`
                          ? (panel.spans[panel.index]?.key ?? null)
                          : null
                      }
                      onCite={openPanel(
                        `live-${live.id}`,
                        live.answer.content,
                        live.answer.grounding,
                      )}
                      onRegenerate={
                        live.answer.streaming ? undefined : regenerate
                      }
                    />
                  </>
                )}
              </div>
            </div>
            <div className="mx-auto w-full max-w-[760px] px-4 pb-4 pt-2 sm:px-6">
              {composer}
              <p className="mt-2 text-center text-xs text-text-secondary">
                Answers come only from this repository's code. Check the
                citations before relying on them.
              </p>
            </div>
          </>
        )}
      </div>

      <DiagramDialog
        repoId={repoId}
        request={diagram}
        onClose={() => setDiagram(null)}
        onOpen={(node: DiagramNode, drawn: Diagram) => {
          setDiagram(null);
          setPanel({
            source: `diagram-${drawn.title}`,
            spans: diagramSpans(drawn),
            index: Math.max(
              0,
              drawn.nodes.findIndex((n) => n.id === node.id),
            ),
            noun: drawn.kind === "modules" ? "File" : "Code",
            note: diagramNote(drawn),
          });
        }}
      />

      {codePanel &&
        (panelOverlays ? (
          <div
            className="fixed inset-0 z-30 flex justify-end bg-black/50"
            onClick={(e) => e.target === e.currentTarget && setPanel(null)}
          >
            <div className="animate-in h-full w-full max-w-[520px]">
              {codePanel}
            </div>
          </div>
        ) : (
          <div className="h-full w-[min(40vw,540px)] shrink-0">{codePanel}</div>
        ))}
    </div>
  );
}

function Starter({
  title,
  detail,
  onClick,
  icon,
  pressed,
  code,
}: {
  title: string;
  detail: string;
  onClick: () => void;
  icon?: React.ReactNode;
  pressed?: boolean;
  code?: boolean;
}) {
  // Suggested questions name code in backticks; show those names in the code font.
  const parts = code ? title.split(/(`[^`]+`)/) : [title];
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={pressed}
      className={cn(
        "flex flex-col items-start gap-1.5 rounded-2xl border px-4 py-3.5 text-left transition-colors",
        pressed
          ? "border-success/50 bg-success/5"
          : "border-border-subtle hover:border-border-default hover:bg-base",
      )}
    >
      <span className="flex items-center gap-2 text-sm font-medium text-text-primary">
        {icon}
        <span className="min-w-0 break-words">
          {parts.map((p, i) =>
            p.startsWith("`") ? (
              <code key={i} className="font-mono text-[13px]">
                {p.slice(1, -1)}
              </code>
            ) : (
              p
            ),
          )}
        </span>
      </span>
      <span className="text-[13px] leading-snug text-text-secondary [overflow-wrap:anywhere]">
        {detail}
      </span>
    </button>
  );
}

function UserBubble({ text, focus }: { text: string; focus?: string | null }) {
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-[22px] bg-muted px-[18px] py-3 text-[15px] leading-relaxed">
        {text}
      </div>
      {focus && (
        <span className="pr-2 font-mono text-[11px] text-text-secondary">
          focused on {focus}
        </span>
      )}
    </div>
  );
}

function SavedMessages({
  messages,
  repo,
  conversationId,
  regenerate,
  panel,
  openPanel,
}: {
  messages: StoredMessage[];
  repo: Repo;
  conversationId: string | null;
  regenerate?: (deep?: boolean) => void;
  panel: PanelState | null;
  openPanel: (
    source: string,
    content: string,
    grounding: Grounding | null,
  ) => (numbered: NumberedCitation[], key: string) => void;
}) {
  return (
    <>
      {messages.map((m, i) => {
        if (m.role === "user")
          return <UserBubble key={m.id} text={m.content} />;
        const answer = fromStored(m);
        const source = `m-${m.id}`;
        return (
          <AssistantMessage
            key={m.id}
            answer={answer}
            repo={repo}
            conversationId={conversationId}
            isLast={i === messages.length - 1}
            activeKey={
              panel?.source === source
                ? (panel.spans[panel.index]?.key ?? null)
                : null
            }
            onCite={openPanel(source, answer.content, answer.grounding)}
            onRegenerate={regenerate}
          />
        );
      })}
    </>
  );
}
