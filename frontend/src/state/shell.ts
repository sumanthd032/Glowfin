// The app shell's shared state: the app-wide dialogs any page or shortcut can open, the code
// drawer (the cited code of a tour stop, a diagram box or a file, beside the page), and the
// repository the user is working in.

import { createContext, useContext } from "react";
import type { ReactNode } from "react";

import type { CodeSpan } from "../components/code/CodePanel";

export type ShellDialog =
  "palette" | "shortcuts" | "add-repo" | "history" | null;

/** What the code drawer shows: one or more spans, stepped through with [ and ]. */
export interface DrawerState {
  /** What the spans come from (a brief, a tour, a diagram), to mark the open one there. */
  source: string;
  spans: CodeSpan[];
  index: number;
  /** "Citation", "Stop", "File" or "Code": what one span is called in the drawer's title. */
  noun: string;
  /** What the code shown is evidence for, under it. */
  note?: (span: CodeSpan) => ReactNode;
}

export interface PaletteSeed {
  text?: string;
  mode?: "ask" | "check" | "tour";
}

export interface ShellValue {
  /** The screen is too narrow for side-by-side layouts. */
  narrow: boolean;
  openDialog: (dialog: ShellDialog, seed?: PaletteSeed) => void;
  /** The repository the user is working in (from the address, else the last one opened). */
  currentRepoId: string | null;
  drawer: DrawerState | null;
  openDrawer: (drawer: DrawerState) => void;
  setDrawerIndex: (index: number) => void;
  closeDrawer: () => void;
}

export const ShellContext = createContext<ShellValue | null>(null);

export function useShell(): ShellValue {
  const value = useContext(ShellContext);
  if (!value) throw new Error("useShell must be used inside AppShell");
  return value;
}
