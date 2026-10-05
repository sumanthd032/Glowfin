// How a repository's indexing state reads in the app.

import type { Repo } from "./types";

/** "indexing 62%", "scanning", or nothing when the repository is ready. */
export function indexingLabel(repo: Repo): string | null {
  if (repo.status === "error") return "failed";
  if (repo.status !== "indexing" && repo.status !== "pending") return null;
  const p = repo.progress;
  if (p?.total && p.current !== undefined && p.stage === "embed") {
    return `indexing ${Math.min(99, Math.round((p.current / p.total) * 100))}%`;
  }
  return repo.status === "pending" ? "queued" : "indexing";
}

/** The first 7 characters of the indexed commit. */
export function shortSha(repo: Pick<Repo, "head_sha">): string | null {
  return repo.head_sha ? repo.head_sha.slice(0, 7) : null;
}

/** Percent done while embedding (the long part of indexing), else null. */
export function indexPercent(repo: Repo): number | null {
  const p = repo.progress;
  if (!p?.total || p.current === undefined) return null;
  return Math.min(100, Math.round((p.current / p.total) * 100));
}
