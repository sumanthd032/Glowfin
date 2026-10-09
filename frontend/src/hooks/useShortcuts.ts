// Keyboard shortcuts. "mod" is ⌘ on macOS and Ctrl elsewhere. Two-key sequences are written with
// a space ("g b": press g, then b within a second). Single-key shortcuts ("/", "?", "j", "[") are
// ignored while the user is typing in a field, and all of them while a dialog is open unless they
// say otherwise.

import { useEffect, useRef } from "react";

export interface Shortcut {
  /** e.g. "mod+k", "mod+shift+o", "/", "?", "escape", "g b". */
  keys: string;
  /** Return false to let the key through (nothing to do right now). */
  handler: (event: KeyboardEvent) => boolean | void;
  /** Also fire while focus is in a text field (default: only for shortcuts with mod). */
  inFields?: boolean;
  /** Also fire while a dialog is open (default: dialogs keep their keys). */
  inDialogs?: boolean;
}

function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable ||
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  );
}

function matches(event: KeyboardEvent, keys: string): boolean {
  const parts = keys.toLowerCase().split("+");
  const key = parts[parts.length - 1];
  const mod = parts.includes("mod");
  const shift = parts.includes("shift");
  const alt = parts.includes("alt");
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform);
  const modDown = isMac ? event.metaKey : event.ctrlKey;
  if (mod !== modDown) return false;
  if (alt !== event.altKey) return false;
  if (!mod && (event.metaKey || event.ctrlKey)) return false;
  // "?" and other shifted characters arrive as their own key; only check shift for letters.
  if (/^[a-z]$/.test(key) && shift !== event.shiftKey) return false;
  return event.key.toLowerCase() === key;
}

const SEQUENCE_MS = 1000;

export function useShortcuts(shortcuts: Shortcut[], enabled = true): void {
  const current = useRef(shortcuts);
  current.current = shortcuts;
  const pending = useRef<{ key: string; at: number } | null>(null);

  useEffect(() => {
    if (!enabled) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing) return;
      const inField = typing(event.target);
      const inDialog = Boolean(document.querySelector("dialog[open]"));
      const prefix =
        pending.current && Date.now() - pending.current.at < SEQUENCE_MS
          ? pending.current.key
          : null;
      pending.current = null;
      for (const shortcut of current.current) {
        const parts = shortcut.keys.split(" ");
        if (parts.length === 2) {
          if (inField || inDialog) continue;
          if (prefix === parts[0] && matches(event, parts[1])) {
            if (shortcut.handler(event) === false) continue;
            event.preventDefault();
            return;
          }
          continue;
        }
        if (!matches(event, shortcut.keys)) continue;
        const hasMod = shortcut.keys.toLowerCase().includes("mod+");
        if (inField && !hasMod && !shortcut.inFields) continue;
        if (!shortcut.inDialogs && inDialog) continue;
        if (shortcut.handler(event) === false) continue;
        event.preventDefault();
        return;
      }
      // The first key of a sequence: remember it for the next key press.
      if (!inField && !inDialog) {
        const starts = current.current.some((s) => {
          const parts = s.keys.split(" ");
          return parts.length === 2 && matches(event, parts[0]);
        });
        if (starts)
          pending.current = { key: event.key.toLowerCase(), at: Date.now() };
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled]);
}
