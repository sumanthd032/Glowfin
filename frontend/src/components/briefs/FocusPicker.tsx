// Choose a definition to focus an answer on: type part of a name, move with the arrow keys,
// Enter to pick, Esc to close.

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { FocusChoice, SymbolHit } from "../../lib/types";
import { cn } from "../../lib/utils";

export function FocusPicker({
  repoId,
  onPick,
  onClose,
  placement = "below",
}: {
  repoId: string;
  onPick: (focus: FocusChoice) => void;
  onClose: () => void;
  placement?: "above" | "below";
}) {
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 150);
    return () => clearTimeout(t);
  }, [query]);
  useEffect(() => setActive(0), [debounced]);
  useEffect(() => {
    function onPointer(event: PointerEvent) {
      if (!box.current?.contains(event.target as Node)) onClose();
    }
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [onClose]);

  const results = useQuery({
    queryKey: ["symbols", repoId, debounced],
    queryFn: () => api.findSymbols(repoId, debounced),
    enabled: debounced.length > 0,
    placeholderData: (previous) => previous,
  });
  const hits: SymbolHit[] = debounced ? (results.data ?? []) : [];

  function pick(hit: SymbolHit) {
    onPick({ file: hit.file, line: hit.start, label: hit.name });
  }

  return (
    <div
      ref={box}
      className={cn(
        "animate-in absolute left-0 z-30 w-[min(28rem,calc(100vw-3rem))] rounded-xl border border-border-default bg-elevated p-2 shadow-xl shadow-black/40",
        placement === "above" ? "bottom-full mb-2" : "top-full mt-2",
      )}
    >
      <label
        htmlFor="focus-search"
        className="block px-2 pb-2 pt-1 text-xs text-text-secondary"
      >
        Focus the answer on a function, class or method
      </label>
      <input
        id="focus-search"
        autoFocus
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault();
            e.stopPropagation();
            onClose();
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((i) => Math.min(i + 1, hits.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((i) => Math.max(i - 1, 0));
          } else if (e.key === "Enter") {
            e.preventDefault();
            if (hits[active]) pick(hits[active]);
          }
        }}
        role="combobox"
        aria-expanded={hits.length > 0}
        aria-controls="focus-results"
        aria-activedescendant={hits[active] ? `focus-hit-${active}` : undefined}
        placeholder="Type a name, e.g. handle_request"
        spellCheck={false}
        autoComplete="off"
        className="field rounded-lg font-mono"
      />
      <ul
        id="focus-results"
        role="listbox"
        aria-label="Definitions"
        className="mt-1 max-h-64 overflow-y-auto"
      >
        {hits.map((hit, i) => (
          <li
            key={`${hit.file}:${hit.start}:${hit.name}`}
            id={`focus-hit-${i}`}
            role="option"
            aria-selected={i === active}
            onMouseEnter={() => setActive(i)}
            onClick={() => pick(hit)}
            className={cn(
              "cursor-pointer rounded-lg px-2.5 py-2",
              i === active ? "bg-muted" : "",
            )}
          >
            <span className="flex items-baseline gap-2">
              <span className="truncate font-mono text-[13px] text-text-primary">
                {hit.name}
              </span>
              <span className="shrink-0 text-xs text-text-secondary">
                {hit.kind}
              </span>
            </span>
            <span className="block truncate font-mono text-xs text-text-secondary">
              {hit.file}:{hit.start}
            </span>
          </li>
        ))}
        {debounced && results.isSuccess && hits.length === 0 && (
          <li className="px-2.5 py-3 text-sm text-text-secondary">
            No definition by that name.
          </li>
        )}
      </ul>
    </div>
  );
}
