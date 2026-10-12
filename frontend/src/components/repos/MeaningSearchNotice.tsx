// A slim notice above the briefs while a repository can be asked about but search by meaning is
// unfinished: how far embedding has got and how long it has left, or, when an earlier run was
// stopped, a button to finish it. Briefs work meanwhile; they find code by its words and names.

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, RefreshCw } from "lucide-react";

import { api } from "../../lib/api";
import { meaningSearch } from "../../lib/repos";
import type { Repo } from "../../lib/types";
import { formatEta } from "../../lib/utils";

export function MeaningSearchNotice({ repo }: { repo: Repo }) {
  const queryClient = useQueryClient();
  const finish = useMutation({
    mutationFn: () => api.reindexRepo(repo.id),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ["repos"] }),
        queryClient.invalidateQueries({ queryKey: ["repo", repo.id] }),
      ]),
  });
  const meaning = meaningSearch(repo);
  if (!meaning) return null;
  const eta = formatEta(meaning.etaSeconds);

  return (
    <div
      role="status"
      aria-live="polite"
      className="relative shrink-0 border-b border-border-subtle bg-base"
    >
      <div className="mx-auto flex w-full max-w-[1240px] flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 text-[13px] sm:px-6">
        {meaning.running ? (
          <>
            <span className="text-text-primary">
              Adding search by meaning: {meaning.percent}%
              {eta ? ` · ${eta}` : ""}
            </span>
            <span className="text-text-secondary">
              Briefs work now and find code by its words and names; they find
              more as this finishes.
            </span>
          </>
        ) : (
          <>
            <span className="text-text-primary">
              Search by meaning covers {meaning.percent}% of {repo.name}.
            </span>
            <span className="text-text-secondary">
              Briefs may miss code described in other words.
            </span>
            <button
              type="button"
              onClick={() => finish.mutate()}
              disabled={finish.isPending}
              className="btn-secondary min-h-[30px] rounded-lg px-2.5 text-[13px]"
            >
              {finish.isPending ? (
                <Loader2
                  size={13}
                  className="animate-spin"
                  aria-hidden="true"
                />
              ) : (
                <RefreshCw size={13} aria-hidden="true" />
              )}
              Finish indexing
            </button>
            {finish.isError && (
              <span className="text-danger">{finish.error.message}</span>
            )}
          </>
        )}
      </div>
      {meaning.running && (
        <div
          className="absolute inset-x-0 bottom-0 h-px bg-accent-grad transition-all duration-700"
          style={{ width: `${Math.max(meaning.percent, 2)}%` }}
          role="progressbar"
          aria-label="Search by meaning"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={meaning.percent}
        />
      )}
    </div>
  );
}
