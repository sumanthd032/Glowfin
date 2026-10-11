// Doc drift: where the docs and the code disagree. Runs a check with live progress (or loads the
// latest report), then shows each finding beside the code that settles it, in tabs (needs
// attention, not settled, supported, dismissed), filterable by check and by doc file. Findings
// needing attention come most certain first; the least certain stay folded away until asked
// for. Findings can be dismissed and restored; j and k move between them.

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
import { CONFIDENCE } from "../lib/drift";
import { PageHeader } from "../components/shell/PageHeader";
import { useShortcuts } from "../hooks/useShortcuts";
import { formatTokens } from "../lib/answer";
import { commitUrl, shortSha } from "../lib/repos";
import { streamSSE } from "../hooks/useSSE";
import { useRepo } from "../hooks/useRepos";
import { api, endpoints } from "../lib/api";
import type {
  DriftConfidence,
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

const RANK: Record<DriftConfidence, number> = { low: 0, medium: 1, high: 2 };

/** Documentation the check leaves out, by role (see glowfin.drift.docset). */
// Why a role is skipped: one, then several ("1 translation", "12 translations").
const ROLE_LABELS: Record<string, [string, string]> = {
  versioned: ["doc of an older release", "docs of older releases"],
  translation: ["translation", "translations"],
  design: ["proposal or design doc", "proposals and design docs"],
  history: ["changelog or migration guide", "changelogs and migration guides"],
  blog: ["blog post", "blog posts"],
  generated: ["generated reference", "generated references"],
  template: ["template", "templates"],
  fixture: ["test fixture", "test fixtures"],
  vendored: ["vendored doc", "vendored docs"],
  legal: ["licence or notice", "licences and notices"],
  excluded: [
    "file excluded in .glowfin.toml",
    "files excluded in .glowfin.toml",
  ],
};

function isProblem(finding: DriftFindingModel): boolean {
  return finding.status === "contradicted" || finding.status === "stale";
}

function rank(finding: DriftFindingModel): number {
  return RANK[finding.confidence ?? "high"];
}

/** Problems below the report's confidence: folded away unless the reader asks. */
function isHidden(
  finding: DriftFindingModel,
  report: DriftReportModel,
): boolean {
  return (
    isProblem(finding) &&
    !finding.suppressed &&
    rank(finding) < RANK[report.min_confidence ?? "medium"]
  );
}

function inTab(
  finding: DriftFindingModel,
  tab: Tab,
  report: DriftReportModel,
  showLess: boolean,
): boolean {
  if (tab === "suppressed") return Boolean(finding.suppressed);
  if (finding.suppressed) return false;
  if (tab === "attention")
    return isProblem(finding) && (showLess || !isHidden(finding, report));
  return finding.status === tab;
}

function tabCount(
  report: DriftReportModel,
  tab: Tab,
  showLess = false,
): number {
  const { counts } = report;
  if (tab === "attention")
    return (
      (counts.contradicted ?? 0) +
      (counts.stale ?? 0) +
      (showLess ? (counts.hidden ?? 0) : 0)
    );
  if (tab === "suppressed") return counts.suppressed ?? 0;
  return counts[tab] ?? 0;
}

/** "2 certain and 1 likely to look at". */
function attentionSummary(report: DriftReportModel): string {
  const shown = report.findings.filter(
    (f) => isProblem(f) && !f.suppressed && !isHidden(f, report),
  );
  if (shown.length === 0) return "Nothing to fix";
  const parts = (["high", "medium", "low"] as DriftConfidence[])
    .map((level) => {
      const n = shown.filter((f) => (f.confidence ?? "high") === level).length;
      return n ? `${n} ${CONFIDENCE[level].label.toLowerCase()}` : null;
    })
    .filter(Boolean);
  return `${parts.join(" and ")} to look at`;
}

function skippedSummary(report: DriftReportModel): string | null {
  const entries = Object.entries(report.skipped_docs ?? {})
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1]);
  if (entries.length === 0) return null;
  return entries
    .map(([role, n]) => {
      const label = ROLE_LABELS[role];
      return `${n.toLocaleString()} ${label ? label[n === 1 ? 0 : 1] : role}`;
    })
    .join(", ");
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
      className="rounded-[10px] border border-border-subtle bg-base p-4"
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
            className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-text-secondary transition-colors hover:bg-muted hover:text-text-primary"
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
    <div className="flex max-w-[720px] flex-col items-start gap-3 rounded-[10px] border border-dashed border-border-default p-6">
      <GitCompare
        size={28}
        className="text-accent-purple"
        strokeWidth={1.5}
        aria-hidden="true"
      />
      <h2 className="text-lg font-semibold text-text-primary">No check yet</h2>
      <p className="text-sm leading-relaxed text-text-secondary">
        The first check reads the README and the docs and looks up every name,
        flag, path and default they mention. Those checks need no model and take
        seconds to a few minutes on a large repository.
      </p>
      <button
        type="button"
        onClick={onRun}
        disabled={running}
        className="btn-primary mt-1 rounded-lg"
      >
        {running ? (
          <Loader2 size={16} className="animate-spin" />
        ) : (
          <GitCompare size={16} />
        )}
        {running ? "Checking" : "Check the docs"}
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
  const [active, setActive] = useState<string | null>(null);
  const [showLess, setShowLess] = useState(false);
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
          else if (event === "partial") {
            // The checks that need no LLM are done: show their findings now.
            queryClient.setQueryData(
              ["drift", repoId],
              data as DriftReportModel,
            );
            setTab("attention");
          } else if (event === "usage") setUsage(data as Usage);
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
    const shown = report.findings.filter(
      (f) =>
        inTab(f, tab, report, showLess) &&
        (kind === "all" || (f.kind ?? "claim") === kind) &&
        (docFile === "all" || f.doc_file === docFile),
    );
    // Most certain first, then in the order of the docs.
    return tab === "attention"
      ? [...shown].sort(
          (a, b) =>
            rank(b) - rank(a) ||
            a.doc_file.localeCompare(b.doc_file) ||
            a.doc_line - b.doc_line,
        )
      : shown;
  }, [report, tab, kind, docFile, showLess]);

  const keyOf = (f: DriftFindingModel, i: number) =>
    f.fingerprint ?? `${f.doc_file}-${f.doc_line}-${i}`;
  const move = (step: number) => {
    if (findings.length === 0) return false;
    const at = active
      ? findings.findIndex((f, i) => keyOf(f, i) === active)
      : -1;
    const next = Math.min(findings.length - 1, Math.max(0, at + step));
    const key = keyOf(findings[next], next);
    setActive(key);
    document
      .getElementById(`finding-${next}`)
      ?.scrollIntoView({ block: "center", behavior: "smooth" });
  };
  useShortcuts([
    { keys: "j", handler: () => move(1) },
    { keys: "k", handler: () => move(-1) },
  ]);

  const sha = repo ? shortSha(repo) : null;
  const header = (
    <PageHeader
      eyebrow="Doc drift"
      title="Where the docs and the code disagree"
      subtitle={
        <>
          Names the code doesn't have any more, documented values that differ,
          and statements the code contradicts
          {sha ? (
            <>
              , checked against commit{" "}
              <span className="font-mono text-[14px]">{sha}</span>
            </>
          ) : null}
          .
        </>
      }
      actions={
        report ? (
          <button
            type="button"
            onClick={runCheck}
            disabled={running}
            className="btn-secondary min-h-[36px] rounded-lg"
          >
            {running ? (
              <Loader2 size={15} className="animate-spin" />
            ) : (
              <RefreshCw size={15} aria-hidden="true" />
            )}
            {running ? "Checking" : "Check again"}
          </button>
        ) : undefined
      }
    />
  );

  const errorPanel = runError && (
    <div className="flex items-start gap-2 rounded-[10px] border border-danger/30 bg-danger/5 p-3 text-sm text-text-primary">
      <AlertTriangle
        size={16}
        className="mt-0.5 shrink-0 text-danger"
        aria-hidden="true"
      />
      <span>{runError}</span>
    </div>
  );

  const body = (() => {
    if (latest.isLoading)
      return <div className="h-40 animate-pulse rounded-[10px] bg-base" />;
    if (!report)
      return (
        <>
          {errorPanel}
          {running ? (
            <RunProgress
              event={progress}
              onCancel={() => controller.current?.abort()}
            />
          ) : (
            <EmptyState onRun={runCheck} running={running} />
          )}
        </>
      );

    const visibleTabs = TABS.filter(
      (t) => t.id !== "suppressed" || tabCount(report, t.id) > 0,
    );
    const attention = tabCount(report, "attention");
    const hidden = report.counts.hidden ?? 0;
    const skipped = skippedSummary(report);
    return (
      <>
        {errorPanel}
        {report.notice && !running && (
          <div className="flex items-start gap-2 rounded-[10px] border border-warning/30 bg-warning/5 p-3 text-sm text-text-primary">
            <Info
              size={16}
              className="mt-0.5 shrink-0 text-warning"
              aria-hidden="true"
            />
            <span>{report.notice}</span>
          </div>
        )}
        {!running &&
          (report.notes ?? []).map((note) => (
            <div
              key={note}
              className="flex items-start gap-2 rounded-[10px] border border-border-subtle bg-base p-3 text-sm text-text-soft"
            >
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-text-secondary"
                aria-hidden="true"
              />
              <span>{note}</span>
            </div>
          ))}
        {running && (
          <RunProgress
            event={progress}
            onCancel={() => controller.current?.abort()}
          />
        )}

        <div className="flex flex-wrap items-center gap-x-7 gap-y-2 rounded-[10px] border border-border-subtle bg-base px-4 py-3 text-[13px] text-text-soft">
          <span>
            <span
              className={attention ? "text-lure" : "text-success"}
              aria-hidden="true"
            >
              ●
            </span>{" "}
            {attentionSummary(report)}
          </span>
          <span>
            {(report.statements ?? report.findings.length).toLocaleString()}{" "}
            statements checked
          </span>
          {skipped && (
            <span
              className="text-text-secondary"
              title="Left out because they aren't meant to describe the current code."
            >
              Not checked: {skipped}
            </span>
          )}
          {usage && (
            <span className="text-text-secondary">
              {usage.calls > 0
                ? `${formatTokens(usage.prompt_tokens + usage.completion_tokens)} tokens this run`
                : "No tokens used this run"}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-end gap-x-4 gap-y-3 border-b border-border-subtle">
          <div
            role="tablist"
            aria-label="Findings"
            className="-mb-px flex flex-wrap"
          >
            {visibleTabs.map(({ id, label }) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={cn(
                  "whitespace-nowrap border-b-2 px-3 py-2.5 text-sm transition-colors",
                  tab === id
                    ? "border-lure text-text-primary"
                    : "border-transparent text-text-secondary hover:text-text-primary",
                )}
              >
                {label}
                <span className="ml-1.5 text-text-secondary">
                  {tabCount(report, id, showLess)}
                </span>
              </button>
            ))}
          </div>
          <div className="mb-2 ml-auto flex flex-wrap items-center gap-2">
            <div
              role="radiogroup"
              aria-label="Check"
              className="flex gap-1 text-[13px]"
            >
              {KINDS.map(({ id, label }) => (
                <button
                  key={id}
                  type="button"
                  role="radio"
                  aria-checked={kind === id}
                  onClick={() => setKind(id)}
                  className={cn(
                    "min-h-[30px] rounded-md px-2.5 transition-colors",
                    kind === id
                      ? "bg-muted text-text-primary"
                      : "text-text-secondary hover:bg-muted/60 hover:text-text-primary",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
            {docFiles.length > 1 && (
              <select
                value={docFile}
                onChange={(e) => setDocFile(e.target.value)}
                aria-label="Documentation file"
                className="min-h-[30px] max-w-[16rem] truncate rounded-md border border-border-default bg-base px-2 font-mono text-xs text-text-soft focus:border-accent-purple focus:outline-none"
              >
                <option value="all">All doc files</option>
                {docFiles.map((file) => (
                  <option key={file} value={file}>
                    {file}
                  </option>
                ))}
              </select>
            )}
          </div>
        </div>

        {findings.length === 0 ? (
          <p className="py-12 text-center text-sm text-text-secondary">
            {kind === "all" && docFile === "all"
              ? tab === "attention" && attention === 0 && hidden > 0
                ? "Nothing certain enough to show."
                : EMPTY_TEXT[tab]
              : "Nothing matches these filters."}
          </p>
        ) : (
          <>
            <div
              aria-hidden="true"
              className="hidden grid-cols-[minmax(0,5fr)_minmax(0,7fr)] gap-x-8 text-[13px] text-text-secondary lg:grid"
            >
              <span className="border-b border-border-subtle pb-2">
                What the docs say
              </span>
              <span className="border-b border-border-subtle pb-2">
                What the code says
              </span>
            </div>
            <div className="flex flex-col gap-9">
              {findings.map((finding, i) => {
                const key = keyOf(finding, i);
                return (
                  <DriftFinding
                    key={key}
                    id={`finding-${i}`}
                    repoId={repoId as string}
                    finding={finding}
                    active={(active ?? keyOf(findings[0], 0)) === key}
                    onActivate={() => setActive(key)}
                    onToggleSuppressed={(f) => suppress.mutate(f)}
                    commitHref={(commit) => commitUrl(repo, commit)}
                    pending={
                      suppress.isPending &&
                      suppress.variables?.fingerprint === finding.fingerprint
                    }
                  />
                );
              })}
            </div>
          </>
        )}
        {tab === "attention" && hidden > 0 && (
          <div className="flex flex-col items-center gap-1 border-t border-border-subtle pt-4 text-center">
            <button
              type="button"
              onClick={() => setShowLess((v) => !v)}
              aria-expanded={showLess}
              className="btn-secondary min-h-[32px] rounded-lg text-[13px]"
            >
              {showLess
                ? "Hide the less certain findings"
                : `Show ${hidden} less certain finding${hidden === 1 ? "" : "s"}`}
            </button>
            {!showLess && (
              <p className="max-w-[560px] text-xs leading-relaxed text-text-secondary">
                Names the project only used, not defined: they often belong to a
                library the docs describe, so they are left out by default.
              </p>
            )}
          </div>
        )}
      </>
    );
  })();

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      {header}
      <div className="mx-auto flex w-full max-w-[1240px] flex-col gap-5 px-4 pb-16 pt-4 sm:px-6">
        {body}
      </div>
    </div>
  );
}
