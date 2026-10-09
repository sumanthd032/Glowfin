// The command bar (Ctrl/⌘ K): one box that starts everything. Type a question to start a brief,
// or pick "check" or "tour" for the same text; jump to a definition, a file or an earlier brief;
// or go anywhere in the app. Arrow keys move, Enter chooses, Esc closes.

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Braces,
  CornerDownLeft,
  FileCode2,
  FileText,
  FileWarning,
  FolderGit2,
  Keyboard,
  Loader2,
  Map as MapIcon,
  MessageSquareText,
  Plus,
  Route,
  Search,
  Settings,
  ShieldCheck,
  SquarePen,
} from "lucide-react";

import { useConversations } from "../../hooks/useConversations";
import { useRepos } from "../../hooks/useRepos";
import { api } from "../../lib/api";
import type { BriefsNav, ToursNav } from "../../lib/nav";
import { readPref } from "../../lib/storage";
import { cn, relativeTime } from "../../lib/utils";
import { useChatStreams } from "../../state/chatStreams";
import { useShell, type PaletteSeed } from "../../state/shell";
import { Dialog } from "../ui/Dialog";

interface Item {
  id: string;
  group: string;
  icon: ReactNode;
  title: ReactNode;
  detail?: ReactNode;
  hint?: string;
  run: () => void;
}

function useDebounced(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return debounced;
}

/** Text with the part matching the query in the primary colour. */
function Match({ text, query }: { text: string; query: string }) {
  const at = query ? text.toLowerCase().indexOf(query.toLowerCase()) : -1;
  if (at < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, at)}
      <span className="text-text-primary underline decoration-lure/60 underline-offset-2">
        {text.slice(at, at + query.length)}
      </span>
      {text.slice(at + query.length)}
    </>
  );
}

export function CommandPalette({
  open,
  onClose,
  seed,
}: {
  open: boolean;
  onClose: () => void;
  seed: PaletteSeed | null;
}) {
  const navigate = useNavigate();
  const { currentRepoId, openDialog, openDrawer } = useShell();
  const { start } = useChatStreams();
  const repos = useRepos();
  const repo = repos.data?.find((r) => r.id === currentRepoId);
  const ready = repo?.status === "ready";
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const list = useRef<HTMLUListElement>(null);
  const query = text.trim();
  const debounced = useDebounced(query, 140);

  useEffect(() => {
    if (open) {
      setText(seed?.text ?? "");
      setActive(0);
    }
  }, [open, seed]);

  const symbols = useQuery({
    queryKey: ["symbols", currentRepoId, debounced],
    queryFn: () => api.findSymbols(currentRepoId as string, debounced),
    enabled: open && ready && debounced.length > 1,
    placeholderData: (previous) => previous,
    staleTime: 60_000,
  });
  const files = useQuery({
    queryKey: ["files", currentRepoId, debounced],
    queryFn: () => api.findFiles(currentRepoId as string, debounced),
    enabled: open && ready && debounced.length > 1,
    placeholderData: (previous) => previous,
    staleTime: 60_000,
  });
  const briefs = useConversations(
    open && currentRepoId ? currentRepoId : undefined,
    debounced,
  );

  // Only results for exactly what is typed may take the first place (and so the Enter key):
  // while the search catches up with fast typing, the shown results are for older text.
  const lookup = useMemo(() => {
    if (!debounced || debounced !== query || /\s/.test(debounced)) return false;
    if (symbols.isPlaceholderData || files.isPlaceholderData) return false;
    const want = debounced.toLowerCase();
    return (
      (symbols.data ?? []).some((h) => h.name.toLowerCase() === want) ||
      (files.data ?? []).some((h) => {
        const path = h.path.toLowerCase();
        return path === want || path.endsWith(`/${want}`);
      })
    );
  }, [
    debounced,
    query,
    symbols.data,
    files.data,
    symbols.isPlaceholderData,
    files.isPlaceholderData,
  ]);

  const items = useMemo<Item[]>(() => {
    const out: Item[] = [];
    const base = currentRepoId ? `/r/${currentRepoId}` : null;
    const close = (fn: () => void) => () => {
      onClose();
      fn();
    };

    const write: Item[] = [];
    const found: Item[] = [];
    // A statement to check needs a few words; one name is better asked about or toured.
    const statement = query.split(/\s+/).length >= 3;
    if (base && ready && query) {
      write.push(
        {
          id: "ask",
          group: "Write a brief",
          icon: <SquarePen size={16} />,
          title: (
            <>
              Ask: <span className="text-text-primary">{query}</span>
            </>
          ),
          hint: "Enter",
          run: close(() => {
            const turn = start({
              repoId: currentRepoId as string,
              conversationId: null,
              question: query,
              deep: readPref("deep", false),
              baseCount: 0,
            });
            navigate(base, { state: { turn } satisfies BriefsNav });
          }),
        },
        ...(statement
          ? [
              {
                id: "check",
                group: "Write a brief",
                icon: <ShieldCheck size={16} />,
                title: "Check this statement against the code",
                detail:
                  "Supported, contradicted or not settled, with the lines that decide it",
                run: close(() =>
                  navigate(base, {
                    state: { check: query } satisfies BriefsNav,
                  }),
                ),
              },
            ]
          : []),
        {
          id: "tour",
          group: "Write a brief",
          icon: <Route size={16} />,
          title: (
            <>
              Tour: <span className="text-text-primary">{query}</span>
            </>
          ),
          detail: "A reading path through the code behind it, stop by stop",
          run: close(() =>
            navigate(`${base}/tours`, {
              state: { topic: query } satisfies ToursNav,
            }),
          ),
        },
      );
    }

    if (ready && debounced.length > 1) {
      for (const hit of (symbols.data ?? []).slice(0, 5)) {
        found.push({
          id: `symbol:${hit.file}:${hit.start}:${hit.name}`,
          group: "Definitions",
          icon: <Braces size={16} />,
          title: (
            <span className="font-mono text-[13px]">
              <Match text={hit.name} query={debounced} />
            </span>
          ),
          detail: (
            <span className="font-mono">
              {hit.kind} · {hit.file}:{hit.start}
            </span>
          ),
          run: close(() =>
            openDrawer({
              source: "palette",
              noun: "Definition",
              index: 0,
              spans: [
                {
                  key: "symbol",
                  file: hit.file,
                  start: hit.start,
                  end: Math.min(hit.end, hit.start + 60),
                  symbol: hit.name,
                },
              ],
            }),
          ),
        });
      }
      for (const hit of (files.data ?? []).slice(0, 5)) {
        found.push({
          id: `file:${hit.path}`,
          group: "Files",
          icon: <FileCode2 size={16} />,
          title: (
            <span className="font-mono text-[13px]">
              <Match text={hit.path} query={debounced} />
            </span>
          ),
          detail: hit.language,
          run: close(() =>
            openDrawer({
              source: "palette",
              noun: "File",
              index: 0,
              spans: [{ key: "file", file: hit.path, start: 1, end: 1 }],
            }),
          ),
        });
      }
    }

    // Typing a name that exists (a definition, or the end of a file path) means "take me
    // there": the jumps come before writing a brief about it.
    if (lookup) out.push(...found, ...write);
    else out.push(...write, ...found);

    if (base) {
      for (const c of (briefs.data ?? []).slice(0, query ? 5 : 6)) {
        out.push({
          id: `brief:${c.id}`,
          group: query ? "Briefs" : "Recent briefs",
          icon: <MessageSquareText size={16} />,
          title: <Match text={c.title} query={debounced} />,
          hint: relativeTime(c.updated_at),
          run: close(() => navigate(`${base}/c/${c.id}`)),
        });
      }
    }

    const commands: Omit<Item, "group">[] = [
      ...(base
        ? [
            {
              id: "go:new",
              icon: <Plus size={16} />,
              title: "New brief",
              run: close(() => navigate(base)),
            },
            {
              id: "go:tours",
              icon: <Route size={16} />,
              title: "Tours",
              run: close(() => navigate(`${base}/tours`)),
            },
            {
              id: "go:map",
              icon: <MapIcon size={16} />,
              title: "Map the code",
              run: close(() => navigate(`${base}/map`)),
            },
            {
              id: "go:drift",
              icon: <FileWarning size={16} />,
              title: "Doc drift",
              run: close(() => navigate(`${base}/drift`)),
            },
            {
              id: "go:history",
              icon: <FileText size={16} />,
              title: "All briefs",
              run: close(() => openDialog("history")),
            },
          ]
        : []),
      {
        id: "go:repos",
        icon: <FolderGit2 size={16} />,
        title: "Repositories",
        run: close(() => navigate("/repos")),
      },
      {
        id: "go:add",
        icon: <Plus size={16} />,
        title: "Add a repository",
        run: close(() => openDialog("add-repo")),
      },
      {
        id: "go:settings",
        icon: <Settings size={16} />,
        title: "Settings",
        run: close(() => navigate("/settings")),
      },
      {
        id: "go:keys",
        icon: <Keyboard size={16} />,
        title: "Keyboard shortcuts",
        run: close(() => openDialog("shortcuts")),
      },
    ];
    const lower = query.toLowerCase();
    for (const c of commands) {
      const title = String(c.title);
      if (!query || title.toLowerCase().includes(lower))
        out.push({
          ...c,
          group: "Go to",
          title: <Match text={title} query={query} />,
        });
    }
    return out;
  }, [
    currentRepoId,
    ready,
    lookup,
    query,
    debounced,
    symbols.data,
    files.data,
    briefs.data,
    start,
    navigate,
    onClose,
    openDialog,
    openDrawer,
  ]);

  useEffect(() => setActive(0), [query, lookup]);
  useEffect(() => {
    list.current
      ?.querySelector<HTMLElement>(`[data-index="${active}"]`)
      ?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const searching =
    ready && debounced.length > 1 && (symbols.isFetching || files.isFetching);

  let lastGroup = "";
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Command bar"
      hideTitle
      className="mt-[12vh] max-w-2xl self-start"
    >
      <div className="-mx-5 -mt-5 -mb-5">
        <div className="flex items-center gap-3 border-b border-border-subtle px-5 py-3.5">
          {searching ? (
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
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActive((i) => Math.min(i + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((i) => Math.max(i - 1, 0));
              } else if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                e.preventDefault();
                items[active]?.run();
              }
            }}
            role="combobox"
            aria-expanded
            aria-controls="palette-results"
            aria-activedescendant={
              items[active] ? `palette-${active}` : undefined
            }
            aria-label="Ask, check a statement, tour a feature or jump to a file"
            placeholder={
              repo
                ? `Ask about ${repo.name}, or jump to a file or definition`
                : "Go to"
            }
            maxLength={2000}
            className="min-w-0 flex-1 bg-transparent text-[16px] text-text-primary outline-none placeholder:text-text-muted"
          />
          <kbd className="hidden rounded-[5px] border border-border-default px-1.5 py-px font-mono text-[11px] text-text-secondary sm:inline">
            Esc
          </kbd>
        </div>
        <ul
          ref={list}
          id="palette-results"
          role="listbox"
          aria-label="Results"
          className="max-h-[min(60vh,520px)] overflow-y-auto p-2"
        >
          {repo && !ready && query && (
            <li className="px-3 py-3 text-sm text-text-secondary">
              {repo.name} is still being indexed. You can ask once it's ready.
            </li>
          )}
          {items.map((item, i) => {
            const header =
              item.group !== lastGroup ? (
                <li
                  role="presentation"
                  className="px-3 pb-1 pt-3 text-xs text-text-secondary first:pt-1"
                >
                  {item.group}
                </li>
              ) : null;
            lastGroup = item.group;
            return (
              <FragmentRow key={item.id} header={header}>
                <li
                  id={`palette-${i}`}
                  data-index={i}
                  role="option"
                  aria-selected={i === active}
                  onMouseMove={() => setActive(i)}
                  onClick={() => item.run()}
                  className={cn(
                    "flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 text-sm",
                    i === active
                      ? "bg-muted text-text-primary"
                      : "text-text-soft",
                  )}
                >
                  <span
                    className={cn(
                      "shrink-0",
                      i === active ? "text-lure" : "text-text-secondary",
                    )}
                    aria-hidden="true"
                  >
                    {item.icon}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{item.title}</span>
                    {item.detail && (
                      <span className="block truncate text-xs text-text-secondary">
                        {item.detail}
                      </span>
                    )}
                  </span>
                  {i === active ? (
                    <CornerDownLeft
                      size={14}
                      className="shrink-0 text-text-secondary"
                      aria-hidden="true"
                    />
                  ) : (
                    item.hint && (
                      <span className="shrink-0 text-xs text-text-secondary">
                        {item.hint === "Enter" ? (
                          <ArrowRight size={14} aria-hidden="true" />
                        ) : (
                          item.hint
                        )}
                      </span>
                    )
                  )}
                </li>
              </FragmentRow>
            );
          })}
        </ul>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border-subtle px-5 py-2.5 text-xs text-text-secondary">
          <span>
            <kbd className="font-mono">↑ ↓</kbd> to move
          </span>
          <span>
            <kbd className="font-mono">Enter</kbd> to choose
          </span>
          {repo && ready && (
            <span className="ml-auto">
              Answers come only from {repo.name}, with the lines they cite
            </span>
          )}
        </div>
      </div>
    </Dialog>
  );
}

function FragmentRow({
  header,
  children,
}: {
  header: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      {header}
      {children}
    </>
  );
}
