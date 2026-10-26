// react-query hooks for repository data. The list auto-refetches while any repo is mid-index so
// the UI reflects indexing → ready transitions without a manual reload, and, less often, while a
// ready repo is still being embedded.

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryResult,
} from "@tanstack/react-query";

import { api } from "../lib/api";
import { isIndexing } from "../lib/repos";
import type { AddRepoRequest, Repo } from "../lib/types";

const REPOS_KEY = ["repos"] as const;

/** How often to refresh: quickly while a repo is being indexed, slowly while one is only being
 * embedded (it can be used meanwhile), not at all otherwise. */
function refreshEvery(repos: Repo[]): number | false {
  if (repos.some((r) => r.status === "pending" || r.status === "indexing"))
    return 1500;
  return repos.some(isIndexing) ? 5000 : false;
}

export function useRepos(): UseQueryResult<Repo[]> {
  return useQuery({
    queryKey: REPOS_KEY,
    queryFn: api.listRepos,
    // Stop polling while requests fail (a server that now wants a token, or one that stopped).
    refetchInterval: (query) =>
      query.state.error ? false : refreshEvery(query.state.data ?? []),
  });
}

export function useRepo(id: string | undefined): UseQueryResult<Repo> {
  return useQuery({
    queryKey: ["repo", id],
    queryFn: () => api.getRepo(id as string),
    enabled: Boolean(id),
    refetchInterval: (query) =>
      query.state.data && !query.state.error
        ? refreshEvery([query.state.data])
        : false,
  });
}

export function useAddRepo() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AddRepoRequest) => api.addRepo(body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: REPOS_KEY }),
  });
}

export function useDeleteRepo() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.deleteRepo(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: REPOS_KEY }),
  });
}
