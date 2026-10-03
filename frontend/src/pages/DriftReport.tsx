// Drift Report page: runs a drift check with live progress (or loads the latest report), then
// shows findings in tabs (needs attention / not settled / supported / dismissed), filterable by
// the check that decided them and by documentation file. Findings can be dismissed and restored.

import { useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  GitCompare,
  Info,
  Loader2,
  RefreshCw,
  Square,
} from "lucide-react";

import { DriftFinding } from "../components/DriftFinding";
import { streamSSE } from "../hooks/useSSE";
import { useRepo } from "../hooks/useRepos";
import { api, endpoints } from "../lib/api";
import type {
  DriftFinding as DriftFindingModel,
  DriftKind,
  DriftProgressEvent,
  DriftReport as DriftReportModel,
  Usage,
} from "../lib/types";
import { cn } from "../lib/utils";

type Tab = "attention" | "not_found" | "supported" | "suppressed";
type KindFilter = "all" | DriftKind;

const TABS: { id: Tab; label: string; dot: string }[] = [
  { id: "attention", label: "Needs attention", dot: "text-danger" },
  { id: "not_found", label: "Not settled", dot: "text-warning" },
  { id: "supported", label: "Supported", dot: "text-success" },
  { id: "suppressed", label: "Dismissed", dot: "text-text-muted" },
];

const KINDS: { id: KindFilter; label: string }[] = [
  { id: "all", label: "All checks" },
  { id: "reference", label: "Names" },
  { id: "value", label: "Values" },
  { id: "claim", label: "Statements" },
];

const EMPTY_TEXT: Record<Tab, string> = {
  attention: "No stale or contradicted documentation found.",
  not_found: "Every statement that was checked was settled.",
  supported: "No supported statements to show.",
  suppressed: "Nothing has been dismissed.",
};

function inTab(finding: DriftFindingModel, tab: Tab): boolean {
  if (tab === "suppressed") return Boolean(finding.suppressed);
  if (finding.suppressed) return false;
  if (tab === "attention")
    return finding.status === "contradicted" || finding.status === "stale";
  return finding.status === tab;
}

function tabCount(report: DriftReportModel, tab: Tab): number {
  const { counts } = report;
  if (tab === "attention")
    return (counts.contradicted ?? 0) + (counts.stale ?? 0);
  if (tab === "suppressed") return counts.suppressed ?? 0;
  return counts[tab] ?? 0;
}

function RunProgress({
  event,
  onCancel,
}: {
  event: DriftProgressEvent | null;
  onCancel: () => void;
}) {
  const total = event?.total ?? 0;
  const current = event?.current ?? 0;
  const counting = event?.stage === "claims" && total > 0;
  const percent = counting
    ? Math.min(100, Math.round((current / total) * 100))
    : undefined;
  return (
    <div
      className="mb-6 rounded-lg border border-border-subtle bg-muted/50 p-4 backdrop-blur-glass"
      role="status"
      aria-live="polite"
    >
      <div className="flex items-center justify-between gap-4">
        <span className="flex items-center gap-2 text-sm font-medium text-text-primary">
          <Loader2 size={15} className="animate-spin text-accent-purple" />
          {event?.message ?? "Reading the documentation"}
        </span>
        <div className="flex items-center gap-3">
          {counting && (
            <span className="font-mono text-xs text-text-secondary">
              {current} / {total}
            </span>
          )}
          <button
            type="button"
            onClick={onCancel}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle px-2.5 py-1 text-xs text-text-secondary transition-colors hover:border-border-strong hover:text-text-primary"
          >
            <Square size={11} /> Stop
          </button>
        </div>
      </div>
      <div className="mt-3 h-1 overflow-hidden rounded-full bg-border-subtle">
        <div
          className={cn(
            "h-full bg-accent-grad transition-all duration-300",
            !counting && "animate-pulse",
          )}
          style={{
            width: percent !== undefined ? `${Math.max(percent, 4)}%` : "35%",
          }}
        />
      </div>
    </div>
  );
}

function EmptyState({
  onRun,
  running,
}: {
  onRun: () => void;
  running: boolean;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border-default py-20 text-center">
      <GitCompare size={40} className="text-accent-purple" strokeWidth={1.25} />
      <h2 className="mt-4 text-xl font-medium text-text-primary">
        No drift report yet
      </h2>
      <p className="mt-1 max-w-sm text-sm text-text-secondary">
        Check the documentation against the code: names that aren't in the code,
        documented values that differ, and statements the code contradicts.
      </p>
      <button
        type="button"
        onClick={onRun}
        disabled={running}
        className="mt-5 inline-flex items-center gap-2 rounded-lg bg-accent-grad px-4 py-2 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-60"
      >
        {running ? (
          <Loader2 size={16} className="animate-spin" />
        ) : (
          <GitCompare size={16} />
        )}
        {running ? "Checking…" : "Run drift check"}
      </button>
    </div>
  );
}

export function DriftReport() {
  const { repoId } = useParams<{ repoId: string }>();
  const { data: repo } = useRepo(repoId);
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<Tab>("attention");
  const [kind, setKind] = useState<KindFilter>("all");
  const [docFile, setDocFile] = useState<string>("all");
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<DriftProgressEvent | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), []);

  const latest = useQuery({
    queryKey: ["drift", repoId],
    queryFn: () => api.latestDrift(repoId as string),
    enabled: Boolean(repoId),
    retry: false,
  });
  const report = latest.data;

  const suppress = useMutation({
    mutationFn: (finding: DriftFindingModel) =>
      api.suppressDrift(
        repoId as string,
        finding.fingerprint as string,
        !finding.suppressed,
      ),
    onSuccess: (data: DriftReportModel) => {
      queryClient.setQueryData(["drift", repoId], data);
      // The Dismissed tab disappears with its last finding: don't leave it selected.
      if (!data.counts.suppressed)
        setTab((t) => (t === "suppressed" ? "attention" : t));
    },
  });

  async function runCheck() {
    if (!repoId || running) return;
    const abort = new AbortController();
    controller.current = abort;
    setRunning(true);
    setRunError(null);
    setUsage(null);
    setProgress(null);
    try {
      await streamSSE(endpoints.driftStream(repoId), {
        signal: abort.signal,
        onEvent: ({ event, data }) => {
          if (event === "progress") setProgress(data as DriftProgressEvent);
          else if (event === "usage") setUsage(data as Usage);
          else if (event === "error")
            setRunError((data as { message: string }).message);
          else if (event === "done") {
            queryClient.setQueryData(
              ["drift", repoId],
              data as DriftReportModel,
            );
            setTab("attention");
          }
        },
      });
    } catch (error) {
      if (!abort.signal.aborted) {
        setRunError(
          error instanceof Error ? error.message : "The drift check failed.",
        );
      }
    } finally {
      setRunning(false);
      setProgress(null);
    }
  }

  const docFiles = useMemo(
    () =>
      report ? [...new Set(report.findings.map((f) => f.doc_file))].sort() : [],
    [report],
  );

  const findings = useMemo(() => {
    if (!report) return [];
    return report.findings.filter(
      (f) =>
        inTab(f, tab) &&
        (kind === "all" || (f.kind ?? "claim") === kind) &&
        (docFile === "all" || f.doc_file === docFile),
    );
  }, [report, tab, kind, docFile]);

  if (latest.isLoading) {
    return (
      <div className="mx-auto max-w-4xl px-8 py-8">
        <div className="h-40 animate-pulse rounded-2xl bg-muted" />
      </div>
    );
  }

  const errorPanel = runError && (
    <div className="mb-6 flex items-start gap-2 rounded-lg border border-danger/30 bg-danger/5 p-3 text-sm text-text-primary">
      <AlertTriangle size={16} className="mt-0.5 shrink-0 text-danger" />
      <span>{runError}</span>
    </div>
  );

  if (!report) {
    return (
      <div className="mx-auto max-w-4xl px-8 py-8">
        <h1 className="mb-6 text-xl font-medium text-text-primary">
          Drift Report
        </h1>
        {errorPanel}
        {running ? (
          <RunProgress
            event={progress}
            onCancel={() => controller.current?.abort()}
          />
        ) : (
          <EmptyState onRun={runCheck} running={running} />
        )}
      </div>
    );
  }

  const visibleTabs = TABS.filter(
    (t) => t.id !== "suppressed" || tabCount(report, t.id) > 0,
  );

  return (
    <div className="mx-auto max-w-4xl px-8 py-8">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-medium text-text-primary">
            Drift Report
          </h1>
          <p className="text-sm text-text-secondary">
            {repo?.name ?? report.repo} · {report.findings.length} findings
            {usage && usage.calls > 0
              ? ` · ${(usage.prompt_tokens + usage.completion_tokens).toLocaleString()} tokens this run`
              : usage
                ? " · no tokens used this run"
                : ""}
          </p>
        </div>
        <button
          type="button"
          onClick={runCheck}
          disabled={running}
          className="inline-flex items-center gap-2 rounded-lg border border-border-default px-4 py-2 text-sm text-text-primary transition-colors hover:border-border-strong disabled:opacity-60"
        >
          {running ? (
            <Loader2 size={15} className="animate-spin" />
          ) : (
            <RefreshCw size={15} />
          )}
          {running ? "Checking…" : "Run new check"}
        </button>
      </header>

      {errorPanel}
      {report.notice && !running && (
        <div className="mb-6 flex items-start gap-2 rounded-lg border border-warning/30 bg-warning/5 p-3 text-sm text-text-primary">
          <Info size={16} className="mt-0.5 shrink-0 text-warning" />
          <span>{report.notice}</span>
        </div>
      )}
      {running && (
        <RunProgress
          event={progress}
          onCancel={() => controller.current?.abort()}
        />
      )}

      <div
        className="mb-4 flex flex-wrap gap-1 border-b border-border-subtle"
        role="tablist"
      >
        {visibleTabs.map(({ id, label, dot }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={cn(
              "-mb-px whitespace-nowrap border-b-2 px-4 py-2 text-sm transition-colors",
              tab === id
                ? "border-accent-purple text-text-primary"
                : "border-transparent text-text-secondary hover:text-text-primary",
            )}
          >
            <span className={dot}>●</span> {label}
            <span className="ml-1.5 text-text-muted">
              {tabCount(report, id)}
            </span>
          </button>
        ))}
      </div>

      <div className="mb-6 flex flex-wrap items-center gap-2">
        {KINDS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            aria-pressed={kind === id}
            onClick={() => setKind(id)}
            className={cn(
              "rounded-full border px-3 py-1 text-xs transition-colors",
              kind === id
                ? "border-accent-purple/60 bg-accent-purple/10 text-text-primary"
                : "border-border-subtle text-text-secondary hover:border-border-strong hover:text-text-primary",
            )}
          >
            {label}
          </button>
        ))}
        {docFiles.length > 1 && (
          <select
            value={docFile}
            onChange={(e) => setDocFile(e.target.value)}
            aria-label="Documentation file"
            className="ml-auto max-w-[16rem] truncate rounded-md border border-border-subtle bg-elevated px-2.5 py-1 font-mono text-xs text-text-secondary focus:border-accent-purple focus:outline-none"
          >
            <option value="all">All files</option>
            {docFiles.map((file) => (
              <option key={file} value={file}>
                {file}
              </option>
            ))}
          </select>
        )}
      </div>

      {findings.length === 0 ? (
        <p className="py-12 text-center text-sm text-text-secondary">
          {kind === "all" && docFile === "all"
            ? EMPTY_TEXT[tab]
            : "Nothing matches these filters."}
        </p>
      ) : (
        <div className="space-y-4">
          {findings.map((finding, i) => (
            <DriftFinding
              key={
                finding.fingerprint ??
                `${finding.doc_file}-${finding.doc_line}-${i}`
              }
              finding={finding}
              onToggleSuppressed={(f) => suppress.mutate(f)}
              pending={
                suppress.isPending &&
                suppress.variables?.fingerprint === finding.fingerprint
              }
            />
          ))}
        </div>
      )}
    </div>
  );
}
