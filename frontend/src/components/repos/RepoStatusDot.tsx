// A repository's state at a glance: green when ready (pulsing while search by meaning is still
// being added), pulsing amber while indexing, red on error.

import { meaningSearch } from "../../lib/repos";
import type { Repo } from "../../lib/types";
import { cn } from "../../lib/utils";

export function RepoStatusDot({ repo }: { repo: Repo }) {
  const busy = repo.status === "indexing" || repo.status === "pending";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "h-2 w-2 shrink-0 rounded-full",
        repo.status === "ready" && "bg-success",
        meaningSearch(repo)?.running && "animate-pulse",
        busy && "animate-pulse bg-warning",
        repo.status === "error" && "bg-danger",
      )}
    />
  );
}
