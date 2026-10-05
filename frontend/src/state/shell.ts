// The app shell's shared state: whether the sidebar shows, and the app-wide dialogs that any
// page or shortcut can open.

import { createContext, useContext } from "react";

export type ShellDialog = "search" | "shortcuts" | "add-repo" | null;

export interface ShellValue {
  /** The sidebar is showing (a column on wide screens, a drawer on narrow ones). */
  sidebarOpen: boolean;
  /** The screen is too narrow for the sidebar to sit beside the page. */
  narrow: boolean;
  toggleSidebar: () => void;
  closeSidebarOnNarrow: () => void;
  openDialog: (dialog: ShellDialog) => void;
  /** The repository the user is working in (from the address, else the last one opened). */
  currentRepoId: string | null;
}

export const ShellContext = createContext<ShellValue | null>(null);

export function useShell(): ShellValue {
  const value = useContext(ShellContext);
  if (!value) throw new Error("useShell must be used inside AppShell");
  return value;
}
