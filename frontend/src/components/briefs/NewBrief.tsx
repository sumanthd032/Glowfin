// Starting a brief: ask a question, check a statement or tour a feature, with starting points
// drawn from the repository's own code, the briefs written recently, and what Glowfin knows
// about the repository.

import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, Compass, FileWarning, Map as MapIcon } from "lucide-react";

import { useConversations } from "../../hooks/useConversations";
import { useUsage } from "../../hooks/useSettings";
import { formatTokens } from "../../lib/answer";
import { api } from "../../lib/api";
import type { ToursNav } from "../../lib/nav";
import { shortSha } from "../../lib/repos";
import { readPref, writePref } from "../../lib/storage";
import type { FocusChoice, Repo } from "../../lib/types";
import { cn, timeAgo } from "../../lib/utils";
import { useShell } from "../../state/shell";
import { BriefInput, type BriefMode } from "./BriefInput";
import { CheckResult } from "./CheckResult";

export const ORIENTATION_PROMPT =
  "Give me a tour of this repository: what it does, how the code is organised, the main entry " +
  "points, and where a new contributor should start reading.";

/** A title whose `names` are shown in the code font. */
function CodeTitle({ text }: { text: string }) {
  return (
    <>
      {text.split(/(`[^`]+`)/).map((p, i) =>
        p.startsWith("`") && p.endsWith("`") && p.length > 2 ? (
          <code key={i} className="font-mono text-[0.92em]">
            {p.slice(1, -1)}
          </code>
        ) : (
          p
        ),
      )}
    </>
  );
}

function StartingPoint({
  title,
  detail,
  icon,
  onClick,
}: {
  title: string;
  detail: string;
  icon?: React.ReactNode;
  onClick: () => void;
}) {
  return (
    <li>
      <button
        type="button"
        onClick={onClick}
        className="group flex w-full items-start gap-3 rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-base"
      >
        <span className="mt-0.5 w-4 shrink-0 text-text-secondary group-hover:text-lure">
          {icon ?? <ArrowRight size={15} aria-hidden="true" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] text-text-primary [overflow-wrap:anywhere]">
            <CodeTitle text={title} />
          </span>
          <span className="mt-0.5 block text-[13px] leading-snug text-text-secondary [overflow-wrap:anywhere]">
            {detail}
          </span>
        </span>
      </button>
    </li>
  );
}

interface Props {
  repo: Repo;
  /** Ask a question: starts the brief. */
  onAsk: (question: string, deep: boolean, focus: FocusChoice | null) => void;
  /** A statement to check on arrival (from the command bar). */
  initialCheck?: string;
  initialFocus?: FocusChoice;
}

export function NewBrief({ repo, onAsk, initialCheck, initialFocus }: Props) {
  const navigate = useNavigate();
  const { openDialog } = useShell();
  const [mode, setMode] = useState<BriefMode>(initialCheck ? "check" : "ask");
  const [focus, setFocus] = useState<FocusChoice | null>(initialFocus ?? null);
  const [deep, setDeepState] = useState<boolean>(() => readPref("deep", false));
  const [check, setCheck] = useState<{
    statement: string;
    result: Awaited<ReturnType<typeof api.check>>;
  } | null>(null);
  const recent = useConversations(repo.id);
  const usage = useUsage();
  const drift = useQuery({
    queryKey: ["drift", repo.id],
    queryFn: () => api.latestDrift(repo.id),
    retry: false,
    staleTime: 60_000,
  });
  const suggestions = useQuery({
    queryKey: ["suggestions", repo.id],
    queryFn: () => api.suggestions(repo.id),
    staleTime: 10 * 60_000,
  });

  const runCheck = useMutation({
    mutationFn: (statement: string) => api.check(repo.id, statement),
    onSuccess: (result, statement) => setCheck({ statement, result }),
  });

  useEffect(() => {
    if (initialCheck) {
      setMode("check");
      setCheck(null);
      runCheck.mutate(initialCheck);
    }
    // Only when a new statement arrives from the command bar.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialCheck]);

  useEffect(() => {
    if (initialFocus) {
      setMode("ask");
      setFocus(initialFocus);
    }
  }, [initialFocus]);

  const setDeep = (value: boolean) => {
    setDeepState(value);
    writePref("deep", value);
  };

  const send = (text: string, m: BriefMode) => {
    if (m === "check") {
      setCheck(null);
      runCheck.mutate(text);
    } else if (m === "tour") {
      navigate(`/r/${repo.id}/tours`, {
        state: { topic: text } satisfies ToursNav,
      });
    } else {
      onAsk(text, deep, focus);
    }
  };

  const openFindings = drift.data
    ? (drift.data.counts.contradicted ?? 0) + (drift.data.counts.stale ?? 0)
    : null;
  const briefs = (recent.data ?? []).slice(0, 5);
  const sha = shortSha(repo);

  return (
    <div className="mx-auto grid w-full max-w-[1240px] grid-cols-1 gap-x-12 gap-y-10 px-4 pb-16 pt-8 sm:px-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,4fr)] lg:pt-12">
      <div className="flex min-w-0 flex-col gap-7">
        <div>
          <p className="mb-2 text-[13px] text-text-secondary">New brief</p>
          <h1 className="text-[28px] font-semibold leading-tight [text-wrap:balance] sm:text-[32px]">
            What do you want to know about {repo.name}?
          </h1>
          <p className="mt-3 max-w-[60ch] text-[15px] leading-relaxed text-text-soft">
            Every claim in a brief sits beside the lines it comes from, and
            Glowfin checks each one against the code before you see it.
          </p>
        </div>

        <BriefInput
          id="brief-input"
          repoId={repo.id}
          repoName={repo.name}
          variant="start"
          modes={["ask", "check", "tour"]}
          mode={mode}
          onMode={(m) => {
            setMode(m);
            setCheck(null);
          }}
          onSend={send}
          working={runCheck.isPending}
          deep={deep}
          onDeep={setDeep}
          focus={focus}
          onFocus={setFocus}
          autoFocus
        />

        {runCheck.isError && (
          <p
            role="alert"
            className="rounded-[10px] border border-danger/30 bg-danger/5 px-4 py-3 text-sm"
          >
            {runCheck.error.message}
          </p>
        )}
        {check && (
          <CheckResult
            repoId={repo.id}
            statement={check.statement}
            result={check.result}
            onClose={() => setCheck(null)}
          />
        )}

        <section aria-labelledby="starting-points">
          <h2
            id="starting-points"
            className="mb-2 border-b border-border-subtle pb-2 text-[13px] text-text-secondary"
          >
            Starting points from this code
          </h2>
          <ul className="-mx-3 flex flex-col">
            <StartingPoint
              icon={<Compass size={15} aria-hidden="true" />}
              title="Get oriented"
              detail="What it does, how it's organised and where to start reading"
              onClick={() => onAsk(ORIENTATION_PROMPT, deep, null)}
            />
            {suggestions.isLoading &&
              [0, 1, 2].map((i) => (
                <li key={i} className="px-3 py-3">
                  <span className="block h-3.5 w-2/3 animate-pulse rounded bg-muted" />
                  <span className="mt-2 block h-3 w-1/2 animate-pulse rounded bg-muted" />
                </li>
              ))}
            {(suggestions.data ?? []).map((s) => (
              <StartingPoint
                key={s.prompt}
                title={s.title}
                detail={s.detail}
                onClick={() => onAsk(s.prompt, deep, null)}
              />
            ))}
          </ul>
        </section>
      </div>

      <aside className="flex min-w-0 flex-col gap-8 lg:pt-[52px]">
        <section aria-labelledby="repo-facts">
          <h2
            id="repo-facts"
            className="mb-3 border-b border-border-subtle pb-2 text-[13px] text-text-secondary"
          >
            {repo.name}
          </h2>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            <dt className="text-text-secondary">Indexed at</dt>
            <dd className="font-mono text-[13px] text-text-soft">
              {sha ?? "working tree"}
              <span className="ml-2 font-sans text-text-secondary">
                {timeAgo(repo.updated_at)}
              </span>
            </dd>
            <dt className="text-text-secondary">Files</dt>
            <dd className="text-text-soft">
              {repo.num_files.toLocaleString()} files,{" "}
              {repo.num_chunks.toLocaleString()} pieces of code
            </dd>
            {repo.languages.length > 0 && (
              <>
                <dt className="text-text-secondary">Languages</dt>
                <dd className="text-text-soft">
                  {repo.languages.slice(0, 6).join(", ")}
                  {repo.languages.length > 6
                    ? ` and ${repo.languages.length - 6} more`
                    : ""}
                </dd>
              </>
            )}
          </dl>
          <div className="mt-4 flex flex-col gap-1">
            <Link
              to={`/r/${repo.id}/map`}
              className="flex items-center gap-2.5 rounded-lg px-2 py-2 text-sm text-text-soft hover:bg-base hover:text-text-primary"
            >
              <MapIcon
                size={15}
                className="text-text-secondary"
                aria-hidden="true"
              />
              Map the code
            </Link>
            <Link
              to={`/r/${repo.id}/drift`}
              className="flex items-center gap-2.5 rounded-lg px-2 py-2 text-sm text-text-soft hover:bg-base hover:text-text-primary"
            >
              <FileWarning
                size={15}
                className="text-text-secondary"
                aria-hidden="true"
              />
              Doc drift
              <span
                className={cn(
                  "ml-auto text-xs",
                  openFindings ? "text-lure" : "text-text-secondary",
                )}
              >
                {openFindings === null
                  ? "not checked yet"
                  : openFindings === 0
                    ? "no problems found"
                    : `${openFindings} to look at`}
              </span>
            </Link>
          </div>
        </section>

        {briefs.length > 0 && (
          <section aria-labelledby="recent-briefs">
            <h2
              id="recent-briefs"
              className="mb-2 flex items-baseline justify-between border-b border-border-subtle pb-2 text-[13px] text-text-secondary"
            >
              Recent briefs
              <button
                type="button"
                onClick={() => openDialog("history")}
                className="text-xs text-link hover:text-[#ddd6fe]"
              >
                All briefs
              </button>
            </h2>
            <ul className="-mx-2 flex flex-col">
              {briefs.map((c) => (
                <li key={c.id}>
                  <Link
                    to={`/r/${repo.id}/c/${c.id}`}
                    className="flex items-baseline gap-3 rounded-lg px-2 py-2 text-sm hover:bg-base"
                  >
                    <span className="min-w-0 flex-1 truncate text-text-soft">
                      {c.title}
                    </span>
                    <span className="shrink-0 text-xs text-text-secondary">
                      {timeAgo(c.updated_at)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        {usage.data && (
          <section aria-labelledby="usage-today">
            <h2
              id="usage-today"
              className="mb-3 border-b border-border-subtle pb-2 text-[13px] text-text-secondary"
            >
              Today
            </h2>
            <Link
              to="/settings#usage"
              className="block text-sm text-text-soft hover:text-text-primary"
            >
              {usage.data.budget
                ? `${formatTokens(usage.data.billed_tokens)} of ${formatTokens(
                    usage.data.budget,
                  )} tokens used`
                : `${formatTokens(usage.data.billed_tokens)} tokens used`}
              {usage.data.budget > 0 && (
                <span className="mt-2 block h-1 overflow-hidden rounded-full bg-border-subtle">
                  <span
                    className={cn(
                      "block h-full rounded-full",
                      usage.data.billed_tokens / usage.data.budget > 0.9
                        ? "bg-danger"
                        : "bg-accent-grad",
                    )}
                    style={{
                      width: `${Math.min(
                        100,
                        Math.max(
                          (usage.data.billed_tokens / usage.data.budget) * 100,
                          usage.data.billed_tokens ? 2 : 0,
                        ),
                      )}%`,
                    }}
                  />
                </span>
              )}
            </Link>
          </section>
        )}
      </aside>
    </div>
  );
}
