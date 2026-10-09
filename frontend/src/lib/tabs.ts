// The briefs open as tabs, per repository, kept in the browser so they survive a reload. A small
// external store: components read the list with useTabs and re-render when it changes.

import { useSyncExternalStore } from "react";

import { readPref, writePref } from "./storage";

const MAX_TABS = 12;
const listeners = new Set<() => void>();
const cache = new Map<string, { raw: string; ids: string[] }>();

const key = (repoId: string) => `tabs:${repoId}`;

export function readTabs(repoId: string): string[] {
  const ids = readPref<unknown>(key(repoId), []);
  return Array.isArray(ids)
    ? ids.filter((x): x is string => typeof x === "string")
    : [];
}

function write(repoId: string, ids: string[]): void {
  writePref(key(repoId), ids);
  listeners.forEach((l) => l());
}

/** Add a brief to the tabs (at the end), dropping the oldest when there are too many. */
export function openTab(repoId: string, id: string): void {
  const ids = readTabs(repoId);
  if (ids.includes(id)) return;
  const next = [...ids, id];
  write(
    repoId,
    next.length > MAX_TABS ? next.slice(next.length - MAX_TABS) : next,
  );
}

/** Close a tab; returns the tab to show instead (the one after it, else before), if any. */
export function closeTab(repoId: string, id: string): string | null {
  const ids = readTabs(repoId);
  const at = ids.indexOf(id);
  if (at < 0) return ids[ids.length - 1] ?? null;
  write(
    repoId,
    ids.filter((x) => x !== id),
  );
  return ids[at + 1] ?? ids[at - 1] ?? null;
}

/** Forget tabs whose briefs no longer exist. */
export function pruneTabs(repoId: string, known: Set<string>): void {
  const ids = readTabs(repoId);
  const kept = ids.filter((id) => known.has(id));
  if (kept.length !== ids.length) write(repoId, kept);
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key?.includes("tabs:")) listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

function snapshot(repoId: string): string[] {
  const ids = readTabs(repoId);
  const raw = ids.join(",");
  const hit = cache.get(repoId);
  if (hit && hit.raw === raw) return hit.ids;
  cache.set(repoId, { raw, ids });
  return ids;
}

export function useTabs(repoId: string): string[] {
  return useSyncExternalStore(subscribe, () => snapshot(repoId));
}
