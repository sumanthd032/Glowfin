// The briefs open as tabs under the top bar, like documents: the one being read is underlined in
// the lure colour, a brief being written shows a spinner, and each tab closes with its button or
// a middle click. "+ New brief" and "All briefs" sit at the ends. Alt ← and → move between tabs.

import { useEffect, useMemo, useRef } from "react";
import { Link, useNavigate } from "react-router-dom";
import { History, Loader2, Plus, X } from "lucide-react";

import { useConversations } from "../../hooks/useConversations";
import { useShortcuts } from "../../hooks/useShortcuts";
import { closeTab, pruneTabs, useTabs } from "../../lib/tabs";
import { cn } from "../../lib/utils";
import { useChatStreams } from "../../state/chatStreams";
import { useShell } from "../../state/shell";

export function BriefTabs({
  repoId,
  activeId,
  pendingTitle,
}: {
  repoId: string;
  /** The open brief, or null on the new-brief page. */
  activeId: string | null;
  /** A new brief being written that has no id yet. */
  pendingTitle: string | null;
}) {
  const navigate = useNavigate();
  const { openDialog } = useShell();
  const { turns } = useChatStreams();
  const ids = useTabs(repoId);
  const list = useConversations(repoId);
  const strip = useRef<HTMLDivElement>(null);

  const titles = useMemo(
    () => new Map((list.data ?? []).map((c) => [c.id, c.title])),
    [list.data],
  );

  // Tabs of briefs deleted elsewhere go away once the list is known.
  useEffect(() => {
    if (list.isSuccess && !list.isPlaceholderData)
      pruneTabs(repoId, new Set((list.data ?? []).map((c) => c.id)));
  }, [list.isSuccess, list.isPlaceholderData, list.data, repoId]);

  useEffect(() => {
    strip.current
      ?.querySelector<HTMLElement>("[aria-selected=true]")
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [activeId, ids.length]);

  const order = [...ids];
  const close = (id: string) => {
    const next = closeTab(repoId, id);
    if (id === activeId)
      navigate(next ? `/r/${repoId}/c/${next}` : `/r/${repoId}`);
  };

  useShortcuts([
    {
      keys: "alt+arrowleft",
      handler: () => {
        const at = activeId ? order.indexOf(activeId) : order.length;
        if (at <= 0) return false;
        navigate(`/r/${repoId}/c/${order[at - 1]}`);
      },
    },
    {
      keys: "alt+arrowright",
      handler: () => {
        if (!activeId) return false;
        const at = order.indexOf(activeId);
        if (at < 0 || at >= order.length - 1) return false;
        navigate(`/r/${repoId}/c/${order[at + 1]}`);
      },
    },
  ]);

  const writing = new Set(
    turns
      .filter(
        (t) => t.repoId === repoId && t.answer.streaming && t.conversationId,
      )
      .map((t) => t.conversationId as string),
  );

  const tabClass = (selected: boolean) =>
    cn(
      "group relative flex max-w-[16rem] shrink-0 items-center border-b-2 text-[13px] transition-colors",
      selected
        ? "border-lure text-text-primary"
        : "border-transparent text-text-secondary hover:text-text-primary",
    );

  return (
    <div className="flex shrink-0 items-stretch border-b border-[#1c2128] bg-void px-2 lg:px-4">
      <div
        ref={strip}
        role="tablist"
        aria-label="Open briefs"
        className="flex min-w-0 flex-1 items-stretch overflow-x-auto"
      >
        {order.map((id) => {
          const selected = id === activeId;
          const title = titles.get(id) ?? "Brief";
          return (
            <div key={id} className={tabClass(selected)}>
              <Link
                to={`/r/${repoId}/c/${id}`}
                role="tab"
                aria-selected={selected}
                title={title}
                onAuxClick={(e) => {
                  if (e.button === 1) {
                    e.preventDefault();
                    close(id);
                  }
                }}
                className="flex min-w-0 items-center gap-2 py-2.5 pl-3 pr-1"
              >
                {writing.has(id) && (
                  <Loader2
                    size={12}
                    className="shrink-0 animate-spin text-accent-purple"
                    aria-label="Writing"
                  />
                )}
                <span className="truncate">{title}</span>
              </Link>
              <button
                type="button"
                onClick={() => close(id)}
                aria-label={`Close ${title}`}
                className={cn(
                  "mr-1 flex h-6 w-6 shrink-0 items-center justify-center rounded text-text-secondary hover:bg-muted hover:text-text-primary",
                  selected
                    ? "opacity-100"
                    : "opacity-0 focus:opacity-100 group-hover:opacity-100",
                )}
              >
                <X size={13} />
              </button>
            </div>
          );
        })}
        {pendingTitle !== null && (
          <div className={tabClass(true)}>
            <span
              role="tab"
              aria-selected
              className="flex min-w-0 items-center gap-2 py-2.5 pl-3 pr-3"
            >
              <Loader2
                size={12}
                className="shrink-0 animate-spin text-accent-purple"
                aria-hidden="true"
              />
              <span className="truncate">{pendingTitle || "New brief"}</span>
            </span>
          </div>
        )}
        <Link
          to={`/r/${repoId}`}
          aria-current={
            activeId === null && pendingTitle === null ? "page" : undefined
          }
          className={cn(
            "flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2.5 text-[13px] transition-colors",
            activeId === null && pendingTitle === null
              ? "border-lure text-text-primary"
              : "border-transparent text-text-secondary hover:text-text-primary",
          )}
        >
          <Plus size={14} aria-hidden="true" />
          New brief
        </Link>
      </div>
      <button
        type="button"
        onClick={() => openDialog("history")}
        className="ml-2 flex shrink-0 items-center gap-1.5 px-2 text-[13px] text-text-secondary transition-colors hover:text-text-primary"
        title="All briefs (g h)"
      >
        <History size={14} aria-hidden="true" />
        <span className="hidden sm:inline">All briefs</span>
      </button>
    </div>
  );
}
