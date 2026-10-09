// Every brief about the repository, newest first and grouped by day, with search: open one, or
// rename, export or delete it.

import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Download,
  Loader2,
  MoreHorizontal,
  Pencil,
  Search,
  Trash2,
} from "lucide-react";

import {
  useConversations,
  useDeleteConversation,
  useRenameConversation,
} from "../../hooks/useConversations";
import { api } from "../../lib/api";
import { closeTab } from "../../lib/tabs";
import type { Conversation } from "../../lib/types";
import {
  cn,
  dateGroup,
  downloadText,
  relativeTime,
  slugify,
} from "../../lib/utils";
import { ConfirmDialog, Dialog } from "../ui/Dialog";
import { Menu } from "../ui/Menu";

const GROUP_ORDER = [
  "Today",
  "Yesterday",
  "Previous 7 days",
  "Previous 30 days",
  "Older",
];

function Row({
  repoId,
  conversation,
  current,
  onOpen,
}: {
  repoId: string;
  conversation: Conversation;
  current: boolean;
  onOpen: () => void;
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
    if (next && next !== conversation.title)
      rename.mutate({ id: conversation.id, title: next });
    else setTitle(conversation.title);
  }

  if (editing) {
    return (
      <li>
        <input
          ref={input}
          value={title}
          aria-label="Brief title"
          maxLength={200}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => {
            if (e.key === "Enter") save();
            if (e.key === "Escape") {
              e.stopPropagation();
              e.preventDefault();
              setTitle(conversation.title);
              setEditing(false);
            }
          }}
          className="w-full rounded-lg border border-accent-purple bg-base px-3 py-2 text-sm text-text-primary outline-none"
        />
      </li>
    );
  }

  return (
    <li
      className={cn(
        "group flex items-center gap-1 rounded-lg transition-colors",
        current ? "bg-muted" : "hover:bg-muted/60",
      )}
    >
      <button
        type="button"
        onClick={onOpen}
        className="flex min-w-0 flex-1 items-center gap-3 rounded-lg px-3 py-2 text-left text-sm"
      >
        <span
          className={cn(
            "min-w-0 flex-1 truncate",
            current ? "text-text-primary" : "text-text-soft",
          )}
        >
          {conversation.title}
        </span>
        <span className="shrink-0 text-xs text-text-secondary">
          {relativeTime(conversation.updated_at)}
        </span>
      </button>
      <Menu
        items={[
          {
            label: "Rename",
            icon: <Pencil size={14} />,
            onSelect: () => setEditing(true),
          },
          {
            label: "Export as Markdown",
            icon: <Download size={14} />,
            onSelect: () => {
              void api
                .exportConversation(repoId, conversation.id)
                .then((text) =>
                  downloadText(`${slugify(conversation.title)}.md`, text),
                );
            },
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
            className="icon-btn h-8 w-8 opacity-60 focus:opacity-100 group-hover:opacity-100 aria-expanded:opacity-100"
          >
            <MoreHorizontal size={15} />
          </button>
        )}
      />
      <ConfirmDialog
        open={confirming}
        title="Delete this brief?"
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
              const next = closeTab(repoId, conversation.id);
              if (current)
                navigate(next ? `/r/${repoId}/c/${next}` : `/r/${repoId}`);
            },
          })
        }
      />
    </li>
  );
}

export function BriefHistory({
  open,
  onClose,
  repoId,
}: {
  open: boolean;
  onClose: () => void;
  repoId: string | null;
}) {
  const navigate = useNavigate();
  const { conversationId } = useParams();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 160);
    return () => clearTimeout(t);
  }, [query]);
  useEffect(() => {
    if (!open) setQuery("");
  }, [open]);

  const list = useConversations(open && repoId ? repoId : undefined, debounced);
  const groups = useMemo(() => {
    const by = new Map<string, Conversation[]>();
    for (const c of list.data ?? []) {
      const g = dateGroup(c.updated_at);
      by.set(g, [...(by.get(g) ?? []), c]);
    }
    return GROUP_ORDER.filter((g) => by.has(g)).map(
      (g) => [g, by.get(g) as Conversation[]] as const,
    );
  }, [list.data]);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="All briefs"
      description="Everything asked about this repository, saved on this machine."
      className="max-w-xl"
    >
      <label className="mb-3 flex items-center gap-2.5 rounded-lg border border-border-default bg-base px-3 focus-within:border-accent-purple">
        {list.isFetching ? (
          <Loader2 size={15} className="animate-spin text-text-secondary" />
        ) : (
          <Search
            size={15}
            className="text-text-secondary"
            aria-hidden="true"
          />
        )}
        <input
          data-autofocus
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search titles and answers"
          aria-label="Search briefs"
          className="min-h-[38px] min-w-0 flex-1 bg-transparent text-sm text-text-primary outline-none placeholder:text-text-muted"
        />
      </label>
      <div className="-mx-2 max-h-[55vh] overflow-y-auto px-2">
        {repoId &&
          groups.map(([group, items]) => (
            <section key={group} className="mb-3">
              <h3 className="px-3 pb-1 text-xs text-text-secondary">{group}</h3>
              <ul className="flex flex-col gap-0.5">
                {items.map((c) => (
                  <Row
                    key={c.id}
                    repoId={repoId}
                    conversation={c}
                    current={c.id === conversationId}
                    onOpen={() => {
                      onClose();
                      navigate(`/r/${repoId}/c/${c.id}`);
                    }}
                  />
                ))}
              </ul>
            </section>
          ))}
        {list.isSuccess && groups.length === 0 && (
          <p className="px-3 py-8 text-center text-sm text-text-secondary">
            {debounced ? "No brief mentions that." : "No briefs yet."}
          </p>
        )}
      </div>
    </Dialog>
  );
}
