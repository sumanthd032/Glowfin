// One answer: what was searched, read and verified (collapsible), the answer with citation pills,
// what went wrong if anything did, and copy / regenerate / rate, with the grounding, the tokens
// it cost and how long it took.

import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  ChevronRight,
  CircleSlash,
  Copy,
  Info,
  Loader2,
  RefreshCw,
  ScanSearch,
  Settings as SettingsIcon,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";

import { conversationKey } from "../../hooks/useConversations";
import {
  activitySummary,
  answerMarkdown,
  formatTokens,
  numberCitations,
  type NumberedCitation,
} from "../../lib/answer";
import { api } from "../../lib/api";
import type {
  AnswerView,
  Grounding,
  Repo,
  SentenceCheck,
} from "../../lib/types";
import { cn, copyText } from "../../lib/utils";
import { GlowfinMark } from "../GlowfinMark";
import { AnswerBody } from "./AnswerBody";

const LABEL_STYLE: Record<
  SentenceCheck["label"],
  { text: string; className: string }
> = {
  verified: { text: "Verified", className: "bg-success/10 text-[#7ee2a0]" },
  weak: { text: "Weak support", className: "bg-warning/10 text-[#f0b860]" },
  unsupported: {
    text: "Unsupported",
    className: "bg-danger/10 text-[#ff9b94]",
  },
};

function GroundingChip({ grounding }: { grounding: Grounding }) {
  const sentences = grounding.sentences ?? [];
  const verified = sentences.filter((s) => s.label === "verified").length;
  const unsupported = sentences.filter((s) => s.label === "unsupported").length;
  const all = sentences.length > 0 && verified === sentences.length;
  const tone =
    grounding.verdict === "high" || all
      ? "border-[#1f4d2e] bg-[#12261a] text-[#7ee2a0]"
      : grounding.verdict === "medium" && unsupported === 0
        ? "border-[#4d3d14] bg-[#261f0d] text-[#f0b860]"
        : "border-[#5c1f1c] bg-[#2a1211] text-[#ff9b94]";
  const text = all
    ? "Verified"
    : sentences.length
      ? `${verified} of ${sentences.length} sentences verified`
      : `Grounding ${grounding.verdict}`;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs",
        tone,
      )}
      title={`Grounding score ${Math.round(
        grounding.score * 100,
      )}%: how well the cited lines support the answer`}
    >
      {text} ·{" "}
      {unsupported > 0
        ? `${unsupported} unsupported`
        : `grounding ${grounding.verdict}`}
    </span>
  );
}

function ErrorCard({
  answer,
  canRetry,
  onRetry,
  repoId,
}: {
  answer: AnswerView;
  canRetry: boolean;
  onRetry: (deep?: boolean) => void;
  repoId: string;
}) {
  const queryClient = useQueryClient();
  const reindex = useMutation({
    mutationFn: () => api.reindexRepo(repoId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["repos"] });
      void queryClient.invalidateQueries({ queryKey: ["repo", repoId] });
    },
  });
  const error = answer.error;
  if (!error) return null;

  let title = "Something went wrong";
  let body: React.ReactNode = error.message;
  let action: React.ReactNode = canRetry ? (
    <button
      type="button"
      onClick={() => onRetry()}
      className="btn-secondary min-h-[32px] rounded-lg text-xs"
    >
      <RefreshCw size={13} aria-hidden="true" /> Try again
    </button>
  ) : null;
  const settingsLink = (
    <Link
      to="/settings#model"
      className="btn-secondary min-h-[32px] rounded-lg text-xs"
    >
      <SettingsIcon size={13} aria-hidden="true" /> Open settings
    </Link>
  );

  switch (error.type) {
    case "not_found":
      title = "Not found in this codebase";
      body = answer.deep
        ? "Even a deep search found no code that answers this. Try the names used in the code, or ask about a file or function directly."
        : "No code that answers this came up. Try the names used in the code, or search wider.";
      action =
        canRetry && !answer.deep ? (
          <button
            type="button"
            onClick={() => onRetry(true)}
            className="btn-secondary min-h-[32px] rounded-lg text-xs"
          >
            <ScanSearch size={13} aria-hidden="true" /> Search deeper
          </button>
        ) : null;
      break;
    case "validation_failed":
      title = "No answer could be verified";
      body = `Every draft cited lines that didn't hold up (${error.message}). Nothing unverified is shown.`;
      break;
    case "llm_unconfigured":
    case "llm_model_unavailable":
      title = "The language model isn't ready";
      action = settingsLink;
      break;
    case "budget_exhausted":
      title = "Today's token budget is used up";
      action = settingsLink;
      break;
    case "rate_limited":
      title = "The model provider is limiting requests";
      break;
    case "reindex_required":
      title = "This repository needs indexing again";
      action = (
        <button
          type="button"
          onClick={() => reindex.mutate()}
          disabled={reindex.isPending || reindex.isSuccess}
          className="btn-secondary min-h-[32px] rounded-lg text-xs"
        >
          {reindex.isPending ? (
            <Loader2 size={13} className="animate-spin" />
          ) : (
            <RefreshCw size={13} />
          )}
          {reindex.isSuccess ? "Indexing started" : "Index again"}
        </button>
      );
      break;
    case "network":
      title = "Lost the connection";
      break;
    default:
      break;
  }

  const quiet = error.type === "not_found";
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col gap-2 rounded-2xl border px-4 py-3",
        quiet ? "border-border-subtle bg-base" : "border-danger/30 bg-danger/5",
      )}
    >
      <p className="flex items-center gap-2 text-sm font-medium text-text-primary">
        {quiet ? (
          <CircleSlash
            size={15}
            className="text-text-secondary"
            aria-hidden="true"
          />
        ) : (
          <AlertTriangle size={15} className="text-danger" aria-hidden="true" />
        )}
        {title}
      </p>
      <p className="text-sm leading-relaxed text-text-soft">{body}</p>
      {action && <div className="flex gap-2">{action}</div>}
    </div>
  );
}

interface Props {
  answer: AnswerView;
  repo: Repo;
  conversationId: string | null;
  /** Regenerate is offered on the conversation's last answer only. */
  isLast: boolean;
  activeKey: string | null;
  onCite: (citations: NumberedCitation[], key: string) => void;
  onRegenerate?: (deep?: boolean) => void;
}

export function AssistantMessage({
  answer,
  repo,
  conversationId,
  isLast,
  activeKey,
  onCite,
  onRegenerate,
}: Props) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const [rating, setRating] = useState(answer.feedback);
  const numbered = useMemo(
    () => numberCitations(answer.content, answer.citations),
    [answer.content, answer.citations],
  );

  const rate = useMutation({
    mutationFn: (next: "up" | "down" | null) =>
      api.rateAnswer(
        repo.id,
        conversationId as string,
        answer.messageId as number,
        next,
      ),
    onMutate: (next) => setRating(next),
    onError: () => setRating(answer.feedback),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: conversationKey(repo.id, conversationId as string),
      }),
  });

  const streaming = answer.streaming;
  const current = answer.steps[answer.steps.length - 1] ?? "Searching the code";
  const sentences = answer.grounding?.sentences ?? [];
  const tokens = answer.usage
    ? answer.usage.prompt_tokens +
      answer.usage.completion_tokens -
      answer.usage.cached_tokens
    : null;
  const canRate = Boolean(
    conversationId && answer.messageId && !streaming && answer.content,
  );
  const onCiteKey = (key: string) => onCite(numbered, key);

  return (
    <div className="flex gap-3.5">
      <GlowfinMark size={28} className="mt-0.5 shrink-0" />
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div>
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((o) => !o)}
            className="flex min-h-[28px] items-center gap-1.5 text-left text-[13px] text-text-secondary hover:text-text-soft"
          >
            {streaming && (
              <Loader2
                size={13}
                className="animate-spin text-accent-purple"
                aria-hidden="true"
              />
            )}
            <span aria-live="polite">
              {streaming ? current : activitySummary(answer)}
            </span>
            <ChevronRight
              size={14}
              aria-hidden="true"
              className={cn("transition-transform", open && "rotate-90")}
            />
          </button>
          {open && (
            <div className="animate-in mt-2 flex flex-col gap-3 rounded-2xl border border-border-subtle bg-base p-3.5 text-[13px]">
              <ol className="flex flex-col gap-1.5">
                {answer.steps.map((step, i) => (
                  <li
                    key={`${i}-${step}`}
                    className="flex items-center gap-2 text-text-soft"
                  >
                    {streaming && i === answer.steps.length - 1 ? (
                      <Loader2
                        size={13}
                        className="animate-spin text-accent-purple"
                        aria-hidden="true"
                      />
                    ) : (
                      <Check
                        size={13}
                        className="text-success"
                        aria-hidden="true"
                      />
                    )}
                    {step}
                  </li>
                ))}
                {!streaming && answer.steps.length === 0 && (
                  <li className="text-text-secondary">
                    {activitySummary(answer)}.
                  </li>
                )}
              </ol>
              {sentences.length > 0 && (
                <div>
                  <h3 className="mb-1.5 text-xs font-medium text-text-secondary">
                    Each sentence checked against the lines it cites
                  </h3>
                  <ul className="flex flex-col gap-1.5">
                    {sentences.map((s, i) => (
                      <li key={i} className="flex items-start gap-2">
                        <span
                          className={cn(
                            "mt-px shrink-0 rounded-full px-2 py-px text-[11px]",
                            LABEL_STYLE[s.label].className,
                          )}
                          title={`Support score ${Math.round(s.score * 100)}%`}
                        >
                          {LABEL_STYLE[s.label].text}
                        </span>
                        <span className="text-text-soft">{s.text}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>

        {answer.content && (
          <AnswerBody
            content={answer.content}
            numbered={numbered}
            activeKey={activeKey}
            onCite={onCiteKey}
          />
        )}
        {streaming && answer.content && (
          <span className="sr-only">The answer is still coming in.</span>
        )}

        {answer.notice && (
          <p className="flex items-start gap-2 text-[13px] text-text-secondary">
            <Info size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
            {answer.notice}
          </p>
        )}
        {answer.incomplete && !answer.error && (
          <p className="text-[13px] text-text-secondary">
            Stopped before the answer was finished
            {answer.content ? "; what's shown was verified" : ""}.
          </p>
        )}
        <ErrorCard
          answer={answer}
          repoId={repo.id}
          canRetry={Boolean(isLast && onRegenerate)}
          onRetry={(deep) => onRegenerate?.(deep)}
        />

        {!streaming && (answer.content || answer.usage) && (
          <div className="flex flex-wrap items-center gap-1">
            {answer.content && (
              <button
                type="button"
                aria-label={copied ? "Copied" : "Copy as Markdown with links"}
                title="Copy as Markdown, citations linked to the code"
                onClick={async () => {
                  if (await copyText(answerMarkdown(answer.content, repo))) {
                    setCopied(true);
                    setTimeout(() => setCopied(false), 1500);
                  }
                }}
                className="icon-btn h-[34px] w-[34px]"
              >
                {copied ? (
                  <Check size={16} className="text-success" />
                ) : (
                  <Copy size={16} />
                )}
              </button>
            )}
            {isLast && onRegenerate && (
              <button
                type="button"
                aria-label="Answer again"
                title="Answer again (asks the model again, skipping the saved answer)"
                onClick={() => onRegenerate(answer.deep)}
                className="icon-btn h-[34px] w-[34px]"
              >
                <RefreshCw size={16} />
              </button>
            )}
            {canRate && (
              <>
                <button
                  type="button"
                  aria-label="Good answer"
                  aria-pressed={rating === "up"}
                  onClick={() => rate.mutate(rating === "up" ? null : "up")}
                  className={cn(
                    "icon-btn h-[34px] w-[34px]",
                    rating === "up" && "text-text-primary",
                  )}
                >
                  <ThumbsUp
                    size={16}
                    fill={rating === "up" ? "currentColor" : "none"}
                  />
                </button>
                <button
                  type="button"
                  aria-label="Bad answer"
                  aria-pressed={rating === "down"}
                  onClick={() => rate.mutate(rating === "down" ? null : "down")}
                  className={cn(
                    "icon-btn h-[34px] w-[34px]",
                    rating === "down" && "text-text-primary",
                  )}
                >
                  <ThumbsDown
                    size={16}
                    fill={rating === "down" ? "currentColor" : "none"}
                  />
                </button>
              </>
            )}
            {answer.grounding && (
              <span className="ml-2">
                <GroundingChip grounding={answer.grounding} />
              </span>
            )}
            <span className="ml-auto flex items-center gap-2 text-xs text-text-secondary">
              {answer.deep && <span>Deep search</span>}
              {answer.usage?.cached_answer ? (
                <span title="The same question about the same code was answered before">
                  Saved answer · 0 tokens
                </span>
              ) : (
                tokens !== null && <span>{formatTokens(tokens)} tokens</span>
              )}
              {answer.seconds !== null && (
                <span>{answer.seconds.toFixed(1)} s</span>
              )}
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
