// The sidebar: new chat, search, the repositories, this repository's conversations grouped by
// day, and links to doc drift, repositories and settings, with today's token use at the bottom.

import { useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Download,
  FileWarning,
  FolderGit2,
  MoreHorizontal,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Settings as SettingsIcon,
  SquarePen,
  Trash2,
} from "lucide-react";

import {
  useConversations,
  useDeleteConversation,
  useRenameConversation,
} from "../../hooks/useConversations";
import { useRepos } from "../../hooks/useRepos";
import { useUsage } from "../../hooks/useSettings";
import { formatTokens } from "../../lib/answer";
import { api } from "../../lib/api";
import { modKey } from "../../lib/storage";
import type { Conversation, Repo } from "../../lib/types";
import { indexingLabel } from "../../lib/repos";
import { cn, dateGroup, downloadText, slugify } from "../../lib/utils";
import { useShell } from "../../state/shell";
import { GlowfinMark } from "../GlowfinMark";
import { ConfirmDialog } from "../ui/Dialog";
import { Menu } from "../ui/Menu";

const GROUP_ORDER = [
  "Today",
  "Yesterday",
  "Previous 7 days",
  "Previous 30 days",
  "Older",
];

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

function ChatItem({
  repoId,
  conversation,
  active,
  onNavigate,
}: {
  repoId: string;
  conversation: Conversation;
  active: boolean;
  onNavigate: () => void;
}) {
  const navigate = useNavigate();
  const rename = useRenameConversation(repoId);
  const remove = useDeleteConversation(repoId);
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [title, setTitle] = useState(conversation.title);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) input.current?.select();
  }, [editing]);

  function save() {
    setEditing(false);
    const next = title.trim();
    if (next && next !== conversation.title) {
      rename.mutate({ id: conversation.id, title: next });
    } else {
      setTitle(conversation.title);
    }
  }

  async function exportMarkdown() {
    const text = await api.exportConversation(repoId, conversation.id);
    downloadText(`${slugify(conversation.title)}.md`, text);
  }

  if (editing) {
    return (
      <input
        ref={input}
        value={title}
        aria-label="Conversation title"
        maxLength={200}
        onChange={(e) => setTitle(e.target.value)}
        onBlur={save}
        onKeyDown={(e) => {
          if (e.key === "Enter") save();
          if (e.key === "Escape") {
            setTitle(conversation.title);
            setEditing(false);
          }
        }}
        className="w-full rounded-lg border border-accent-purple bg-base px-2.5 py-[7px] text-sm text-text-primary outline-none"
      />
    );
  }

  return (
    <div
      className={cn(
        "group relative flex items-center rounded-lg transition-colors",
        active ? "bg-muted" : "hover:bg-muted/60",
      )}
    >
      <Link
        to={`/r/${repoId}/c/${conversation.id}`}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        title={conversation.title}
        className={cn(
          "min-w-0 flex-1 truncate rounded-lg py-2 pl-2.5 pr-8 text-sm",
          active ? "text-text-primary" : "text-text-soft",
        )}
      >
        {conversation.title}
      </Link>
      <Menu
        className="absolute right-1"
        items={[
          {
            label: "Rename",
            icon: <Pencil size={14} />,
            onSelect: () => setEditing(true),
          },
          {
            label: "Export as Markdown",
            icon: <Download size={14} />,
            onSelect: () => void exportMarkdown(),
          },
          {
            label: "Delete",
            icon: <Trash2 size={14} />,
            danger: true,
            onSelect: () => setConfirming(true),
          },
        ]}
        trigger={(props) => (
          <button
            {...props}
            type="button"
            aria-label={`Options for ${conversation.title}`}
            className={cn(
              "flex h-7 w-7 items-center justify-center rounded-md text-text-secondary hover:text-text-primary aria-expanded:opacity-100",
              active
                ? "opacity-100"
                : "opacity-0 focus:opacity-100 group-hover:opacity-100",
            )}
          >
            <MoreHorizontal size={15} />
          </button>
        )}
      />
      <ConfirmDialog
        open={confirming}
        title="Delete this conversation?"
        body={
          <>
            <span className="font-medium text-text-primary">
              {conversation.title}
            </span>{" "}
            and its answers will be deleted from this machine. This can't be
            undone.
          </>
        }
        confirmLabel="Delete"
        pending={remove.isPending}
        onClose={() => setConfirming(false)}
        onConfirm={() =>
          remove.mutate(conversation.id, {
            onSuccess: () => {
              setConfirming(false);
              if (active) navigate(`/r/${repoId}`);
            },
          })
        }
      />
    </div>
  );
}

function UsageMeter() {
  const { data } = useUsage();
  if (!data) return null;
  const { billed_tokens: used, budget } = data;
  const share = budget ? Math.min(1, used / budget) : 0;
  return (
    <Link
      to="/settings#usage"
      className="block rounded-lg px-2.5 py-2 text-xs text-text-secondary hover:bg-muted/60 hover:text-text-soft"
    >
      {budget ? (
        <>
          <span>
            {formatTokens(used)} of {formatTokens(budget)} tokens today
          </span>
          <span className="mt-1.5 block h-1 overflow-hidden rounded-full bg-border-subtle">
            <span
              className={cn(
                "block h-full rounded-full",
                share > 0.9
                  ? "bg-danger"
                  : share > 0.7
                    ? "bg-warning"
                    : "bg-accent-grad",
              )}
              style={{ width: `${Math.max(share * 100, used ? 2 : 0)}%` }}
            />
          </span>
        </>
      ) : (
        <span>{formatTokens(used)} LLM tokens today</span>
      )}
    </Link>
  );
}

function DriftLink({
  repoId,
  onNavigate,
}: {
  repoId: string;
  onNavigate: () => void;
}) {
  const { data } = useQuery({
    queryKey: ["drift", repoId],
    queryFn: () => api.latestDrift(repoId),
    retry: false,
    staleTime: 60_000,
  });
  const open = data
    ? (data.counts.contradicted ?? 0) + (data.counts.stale ?? 0)
    : 0;
  return (
    <NavLink
      to={`/r/${repoId}/drift`}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          "flex min-h-[36px] items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors",
          isActive
            ? "bg-muted text-text-primary"
            : "text-text-soft hover:bg-muted/60",
        )
      }
    >
      <FileWarning size={16} aria-hidden="true" />
      Doc drift
      {open > 0 && (
        <span className="ml-auto text-xs text-[#f0b860]">{open} open</span>
      )}
    </NavLink>
  );
}

export function Sidebar() {
  const { toggleSidebar, closeSidebarOnNarrow, openDialog, currentRepoId } =
    useShell();
  const { conversationId } = useParams();
  const repos = useRepos();
  const conversations = useConversations(currentRepoId ?? undefined);

  const groups = useMemo(() => {
    const byGroup = new Map<string, Conversation[]>();
    for (const c of conversations.data ?? []) {
      const group = dateGroup(c.updated_at);
      byGroup.set(group, [...(byGroup.get(group) ?? []), c]);
    }
    return GROUP_ORDER.filter((g) => byGroup.has(g)).map(
      (g) => [g, byGroup.get(g)!] as const,
    );
  }, [conversations.data]);

  const navClass = ({ isActive }: { isActive: boolean }) =>
    cn(
      "flex min-h-[36px] items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors",
      isActive
        ? "bg-muted text-text-primary"
        : "text-text-soft hover:bg-muted/60",
    );

  return (
    <aside
      aria-label="Sidebar"
      className="flex h-full w-[264px] flex-col gap-3 border-r border-[#1c2128] bg-base px-2.5 py-3"
    >
      <div className="flex items-center justify-between px-1.5">
        <Link
          to="/"
          className="flex items-center gap-2 rounded-lg px-1 py-1 font-display text-[17px] font-semibold tracking-tight text-text-primary"
        >
          <GlowfinMark size={26} />
          Glowfin
        </Link>
        <button
          type="button"
          onClick={toggleSidebar}
          aria-label={`Close sidebar (${modKey("⇧S")})`}
          title={`Close sidebar (${modKey("⇧S")})`}
          className="icon-btn"
        >
          <PanelLeftClose size={18} />
        </button>
      </div>

      <div className="flex flex-col gap-0.5">
        {currentRepoId && (
          <Link
            to={`/r/${currentRepoId}`}
            onClick={closeSidebarOnNarrow}
            className="flex min-h-[40px] items-center gap-2.5 rounded-xl px-2.5 text-sm text-text-primary transition-colors hover:bg-muted/60"
          >
            <SquarePen size={17} aria-hidden="true" />
            New chat
            <kbd className="ml-auto font-mono text-[11px] text-text-muted">
              {modKey("⇧O")}
            </kbd>
          </Link>
        )}
        <button
          type="button"
          onClick={() => openDialog("search")}
          className="flex min-h-[40px] items-center gap-2.5 rounded-xl px-2.5 text-left text-sm text-text-primary transition-colors hover:bg-muted/60"
        >
          <Search size={17} aria-hidden="true" />
          Search chats
          <kbd className="ml-auto font-mono text-[11px] text-text-muted">
            {modKey("K")}
          </kbd>
        </button>
      </div>

      <nav aria-label="Repositories" className="flex flex-col gap-0.5">
        <h2 className="px-2.5 pb-1 pt-1.5 text-xs font-normal text-text-secondary">
          Repositories
        </h2>
        {repos.data?.map((repo) => {
          const label = indexingLabel(repo);
          const current = repo.id === currentRepoId;
          return (
            <Link
              key={repo.id}
              to={`/r/${repo.id}`}
              onClick={closeSidebarOnNarrow}
              aria-current={current ? "true" : undefined}
              className={cn(
                "flex min-h-[36px] items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors hover:bg-muted/60",
                current ? "font-medium text-text-primary" : "text-text-soft",
              )}
            >
              <RepoStatusDot repo={repo} />
              <span className="min-w-0 flex-1 truncate">{repo.name}</span>
              {label && (
                <span className="shrink-0 text-xs text-text-secondary">
                  {label}
                </span>
              )}
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => openDialog("add-repo")}
          className="flex min-h-[36px] items-center gap-2.5 rounded-lg px-2.5 text-left text-sm text-text-secondary transition-colors hover:bg-muted/60 hover:text-text-primary"
        >
          <Plus size={15} aria-hidden="true" />
          Add repository
        </button>
      </nav>

      <nav
        aria-label="Chats"
        className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1"
      >
        {currentRepoId &&
          groups.map(([group, items]) => (
            <div key={group} className="mb-2">
              <h2 className="px-2.5 pb-1 pt-1.5 text-xs font-normal text-text-secondary">
                {group}
              </h2>
              <div className="flex flex-col gap-0.5">
                {items.map((c) => (
                  <ChatItem
                    key={c.id}
                    repoId={currentRepoId}
                    conversation={c}
                    active={c.id === conversationId}
                    onNavigate={closeSidebarOnNarrow}
                  />
                ))}
              </div>
            </div>
          ))}
        {currentRepoId && conversations.isSuccess && groups.length === 0 && (
          <p className="px-2.5 py-2 text-xs leading-relaxed text-text-secondary">
            Your questions about this repository will be listed here.
          </p>
        )}
      </nav>

      <div className="flex flex-col gap-0.5 border-t border-[#1c2128] pt-2">
        {currentRepoId && (
          <DriftLink repoId={currentRepoId} onNavigate={closeSidebarOnNarrow} />
        )}
        <NavLink
          to="/repos"
          onClick={closeSidebarOnNarrow}
          className={navClass}
        >
          <FolderGit2 size={16} aria-hidden="true" />
          Repositories
        </NavLink>
        <NavLink
          to="/settings"
          onClick={closeSidebarOnNarrow}
          className={navClass}
        >
          <SettingsIcon size={16} aria-hidden="true" />
          Settings
        </NavLink>
        <UsageMeter />
      </div>
    </aside>
  );
}
