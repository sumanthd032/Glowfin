// The top bar: the logo, the repository (and the commit it was indexed at), the command bar that
// starts everything (Ctrl/⌘ K), and the sections of the app. On narrow screens the sections move
// to their own scrolling row and the command bar shrinks to a button.

import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, FolderGit2, Plus, Search, Settings } from "lucide-react";

import { useRepos } from "../../hooks/useRepos";
import { api } from "../../lib/api";
import { indexingLabel, shortSha } from "../../lib/repos";
import { modKey } from "../../lib/storage";
import type { Repo } from "../../lib/types";
import { cn } from "../../lib/utils";
import { useShell } from "../../state/shell";
import { GlowfinMark } from "../GlowfinMark";
import { RepoStatusDot } from "../repos/RepoStatusDot";
import { Menu } from "../ui/Menu";

function RepoSwitcher({ repo }: { repo: Repo }) {
  const navigate = useNavigate();
  const repos = useRepos();
  const { openDialog } = useShell();
  const sha = shortSha(repo);
  const state = indexingLabel(repo);
  return (
    <Menu
      align="left"
      items={[
        ...(repos.data ?? []).map((r) => ({
          label: r.id === repo.id ? `${r.name} (open)` : r.name,
          icon: <RepoStatusDot repo={r} />,
          onSelect: () => navigate(`/r/${r.id}`),
        })),
        {
          label: "Add a repository",
          icon: <Plus size={14} aria-hidden="true" />,
          onSelect: () => openDialog("add-repo"),
        },
        {
          label: "Manage repositories",
          icon: <FolderGit2 size={14} aria-hidden="true" />,
          onSelect: () => navigate("/repos"),
        },
      ]}
      trigger={(props) => (
        <button
          {...props}
          type="button"
          aria-label={`Repository: ${repo.name}. Switch repository`}
          className="flex min-h-[36px] min-w-0 max-w-[16rem] items-center gap-2 rounded-lg border border-border-default px-3 text-sm text-text-primary transition-colors hover:border-border-strong"
        >
          {repo.status !== "ready" && <RepoStatusDot repo={repo} />}
          <span className="truncate">{repo.name}</span>
          {state ? (
            <span className="shrink-0 text-xs text-text-secondary">
              {state}
            </span>
          ) : (
            sha && (
              <span className="shrink-0 font-mono text-xs text-text-secondary">
                {sha}
              </span>
            )
          )}
          <ChevronDown
            size={13}
            className="shrink-0 text-text-secondary"
            aria-hidden="true"
          />
        </button>
      )}
    />
  );
}

function CommandBar() {
  const { openDialog } = useShell();
  return (
    <>
      <button
        type="button"
        onClick={() => openDialog("palette")}
        aria-keyshortcuts="Control+K Meta+K"
        className="hidden min-h-[38px] min-w-0 flex-1 items-center gap-2.5 rounded-lg border border-border-default bg-void px-3 text-left text-sm text-text-secondary transition-colors hover:border-border-strong hover:text-text-soft md:flex"
      >
        <Search size={15} aria-hidden="true" className="shrink-0" />
        <span className="min-w-0 flex-1 truncate">
          Ask, check a statement, tour a feature or jump to a file
        </span>
        <kbd className="shrink-0 rounded-[5px] border border-border-default px-1.5 py-px font-mono text-[11px] text-text-secondary">
          {modKey("K")}
        </kbd>
      </button>
      <button
        type="button"
        onClick={() => openDialog("palette")}
        aria-label={`Ask, check, tour or jump (${modKey("K")})`}
        className="icon-btn ml-auto md:hidden"
      >
        <Search size={18} />
      </button>
    </>
  );
}

function DriftCount({ repoId }: { repoId: string }) {
  const { data } = useQuery({
    queryKey: ["drift", repoId],
    queryFn: () => api.latestDrift(repoId),
    retry: false,
    staleTime: 60_000,
  });
  const open = data
    ? (data.counts.contradicted ?? 0) + (data.counts.stale ?? 0)
    : 0;
  if (!open) return null;
  return (
    <span className="ml-1.5 text-lure" aria-label={`${open} open findings`}>
      {open}
    </span>
  );
}

function Sections({ repoId }: { repoId: string | null }) {
  const location = useLocation();
  const item = (active: boolean) =>
    cn(
      "inline-flex min-h-[36px] shrink-0 items-center rounded-lg px-3 text-sm transition-colors",
      active
        ? "bg-muted text-text-primary"
        : "text-text-soft hover:bg-muted/60 hover:text-text-primary",
    );
  const base = repoId ? `/r/${repoId}` : null;
  const path = location.pathname;
  const inBriefs =
    base !== null && (path === base || path.startsWith(`${base}/c/`));
  return (
    <nav
      aria-label="Sections"
      className="order-last -mx-1 flex w-[calc(100%+0.5rem)] gap-1 overflow-x-auto px-1 md:order-none md:mx-0 md:w-auto md:overflow-visible md:px-0"
    >
      {base && (
        <>
          <Link
            to={base}
            aria-current={inBriefs ? "page" : undefined}
            className={item(inBriefs)}
          >
            Briefs
          </Link>
          <NavLink
            to={`${base}/tours`}
            className={({ isActive }) => item(isActive)}
          >
            Tours
          </NavLink>
          <NavLink
            to={`${base}/map`}
            className={({ isActive }) => item(isActive)}
          >
            Map
          </NavLink>
          <NavLink
            to={`${base}/drift`}
            className={({ isActive }) => item(isActive)}
          >
            Doc drift
            <DriftCount repoId={repoId as string} />
          </NavLink>
        </>
      )}
      <NavLink
        to="/settings"
        aria-label="Settings"
        title="Settings"
        className={({ isActive }) => cn(item(isActive), "px-2.5")}
      >
        <Settings size={16} aria-hidden="true" />
      </NavLink>
    </nav>
  );
}

export function TopBar() {
  const { currentRepoId } = useShell();
  const repos = useRepos();
  const repo = repos.data?.find((r) => r.id === currentRepoId);
  return (
    <header className="z-30 shrink-0 border-b border-[#1c2128] bg-base">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5 lg:px-6">
        <Link
          to="/"
          className="flex shrink-0 items-center gap-2 rounded-lg py-1 pr-1 font-display text-[18px] font-semibold tracking-tight text-text-primary"
        >
          <GlowfinMark size={26} />
          <span className="hidden sm:inline">Glowfin</span>
        </Link>
        {repo && <RepoSwitcher repo={repo} />}
        {repo ? <CommandBar /> : <div className="flex-1" />}
        <Sections repoId={repo ? repo.id : null} />
      </div>
    </header>
  );
}
