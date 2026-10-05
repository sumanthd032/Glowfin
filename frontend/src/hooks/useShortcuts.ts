// Keyboard shortcuts. "mod" is ⌘ on macOS and Ctrl elsewhere. Single-key shortcuts ("/", "?",
// "[", "]") are ignored while the user is typing in a field, and all of them while a dialog is
// open unless they say otherwise.

import { useEffect, useRef } from "react";

export interface Shortcut {
  /** e.g. "mod+k", "mod+shift+o", "/", "?", "escape". */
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
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform);
  const modDown = isMac ? event.metaKey : event.ctrlKey;
  if (mod !== modDown) return false;
  if (!mod && (event.metaKey || event.ctrlKey || event.altKey)) return false;
  // "?" and other shifted characters arrive as their own key; only check shift for letters.
  if (/^[a-z]$/.test(key) && shift !== event.shiftKey) return false;
  return event.key.toLowerCase() === key;
}

export function useShortcuts(shortcuts: Shortcut[], enabled = true): void {
  const current = useRef(shortcuts);
  current.current = shortcuts;

  useEffect(() => {
    if (!enabled) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing) return;
      for (const shortcut of current.current) {
        if (!matches(event, shortcut.keys)) continue;
        const hasMod = shortcut.keys.toLowerCase().includes("mod+");
        if (typing(event.target) && !hasMod && !shortcut.inFields) continue;
        if (!shortcut.inDialogs && document.querySelector("dialog[open]"))
          continue;
        if (shortcut.handler(event) === false) continue;
        event.preventDefault();
        return;
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled]);
}
