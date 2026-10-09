// A repository's state at a glance: green when ready, pulsing amber while indexing, red on error.

import type { Repo } from "../../lib/types";
import { cn } from "../../lib/utils";

export function RepoStatusDot({ repo }: { repo: Pick<Repo, "status"> }) {
  const busy = repo.status === "indexing" || repo.status === "pending";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "h-2 w-2 shrink-0 rounded-full",
        repo.status === "ready" && "bg-success",
        busy && "animate-pulse bg-warning",
        repo.status === "error" && "bg-danger",
      )}
    />
  );
}
