// Search the current repository's conversations by title and content (Ctrl/⌘ K).

import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2, MessageSquare, Search } from "lucide-react";

import { useConversations } from "../../hooks/useConversations";
import { useRepos } from "../../hooks/useRepos";
import { cn, relativeTime } from "../../lib/utils";
import { Dialog } from "../ui/Dialog";

export function SearchDialog({
  open,
  onClose,
  repoId,
}: {
  open: boolean;
  onClose: () => void;
  repoId: string | null;
}) {
  const navigate = useNavigate();
  const repos = useRepos();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [active, setActive] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 180);
    return () => clearTimeout(t);
  }, [query]);
  useEffect(() => {
    if (!open) {
      setQuery("");
      setDebounced("");
    }
  }, [open]);

  const results = useConversations(
    open && repoId ? repoId : undefined,
    debounced,
  );
  const items = (results.data ?? []).slice(0, 30);
  useEffect(() => setActive(0), [debounced]);
  const repoName = repos.data?.find((r) => r.id === repoId)?.name;

  function go(id: string) {
    onClose();
    navigate(`/r/${repoId}/c/${id}`);
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Search chats"
      hideTitle
      className="max-w-xl"
    >
      <div className="-mx-5 -mt-5">
        <div className="flex items-center gap-3 border-b border-border-subtle px-5 py-3.5">
          {results.isFetching ? (
            <Loader2 size={18} className="animate-spin text-text-secondary" />
          ) : (
            <Search
              size={18}
              className="text-text-secondary"
              aria-hidden="true"
            />
          )}
          <input
            data-autofocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActive((i) => Math.min(i + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((i) => Math.max(i - 1, 0));
              } else if (e.key === "Enter" && items[active]) {
                e.preventDefault();
                go(items[active].id);
              }
            }}
            role="combobox"
            aria-expanded={items.length > 0}
            aria-controls="chat-search-results"
            aria-activedescendant={
              items[active] ? `chat-result-${items[active].id}` : undefined
            }
            aria-label={
              repoName ? `Search chats about ${repoName}` : "Search chats"
            }
            placeholder={
              repoName ? `Search chats about ${repoName}` : "Search chats"
            }
            className="min-w-0 flex-1 bg-transparent text-[15px] text-text-primary outline-none placeholder:text-text-muted"
          />
        </div>
        <ul
          id="chat-search-results"
          role="listbox"
          aria-label="Conversations"
          className="max-h-[50vh] overflow-y-auto p-2"
        >
          {!repoId && (
            <li className="px-3 py-6 text-center text-sm text-text-secondary">
              Open a repository to search its chats.
            </li>
          )}
          {repoId && results.isSuccess && items.length === 0 && (
            <li className="px-3 py-6 text-center text-sm text-text-secondary">
              {debounced ? "No chat mentions that." : "No chats yet."}
            </li>
          )}
          {items.map((c, i) => (
            <li
              key={c.id}
              id={`chat-result-${c.id}`}
              role="option"
              aria-selected={i === active}
              onMouseEnter={() => setActive(i)}
              onClick={() => go(c.id)}
              className={cn(
                "flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5 text-sm",
                i === active ? "bg-muted text-text-primary" : "text-text-soft",
              )}
            >
              <MessageSquare
                size={15}
                className="shrink-0 text-text-secondary"
                aria-hidden="true"
              />
              <span className="min-w-0 flex-1 truncate">{c.title}</span>
              <span className="shrink-0 text-xs text-text-secondary">
                {relativeTime(c.updated_at)}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </Dialog>
  );
}
