// The app's frame: the sidebar (a column on wide screens, a drawer on narrow ones), the routed
// page, the app-wide dialogs and the keyboard shortcuts.

import { useCallback, useEffect, useMemo, useState } from "react";
import { Outlet, useNavigate, useParams } from "react-router-dom";

import { useMediaQuery } from "../../hooks/useMediaQuery";
import { useRepos } from "../../hooks/useRepos";
import { useShortcuts } from "../../hooks/useShortcuts";
import { readPref, writePref } from "../../lib/storage";
import {
  ShellContext,
  type ShellDialog,
  type ShellValue,
} from "../../state/shell";
import { AddRepoForm } from "../repos/AddRepoForm";
import { Dialog } from "../ui/Dialog";
import { SearchDialog } from "./SearchDialog";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { Sidebar } from "./Sidebar";

export function AppShell() {
  const navigate = useNavigate();
  const { repoId } = useParams();
  const repos = useRepos();
  const narrow = useMediaQuery("(max-width: 1023px)");
  const [wideOpen, setWideOpen] = useState(() => readPref("sidebar", true));
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [dialog, setDialog] = useState<ShellDialog>(null);
  const [lastRepo, setLastRepo] = useState<string | null>(() =>
    readPref("lastRepo", null),
  );

  useEffect(() => {
    if (repoId && repoId !== lastRepo) {
      setLastRepo(repoId);
      writePref("lastRepo", repoId);
    }
  }, [repoId, lastRepo]);

  const currentRepoId = useMemo(() => {
    if (repoId) return repoId;
    const list = repos.data ?? [];
    return list.find((r) => r.id === lastRepo)?.id ?? list[0]?.id ?? null;
  }, [repoId, lastRepo, repos.data]);

  const sidebarOpen = narrow ? drawerOpen : wideOpen;

  const toggleSidebar = useCallback(() => {
    if (narrow) setDrawerOpen((o) => !o);
    else
      setWideOpen((o) => {
        writePref("sidebar", !o);
        return !o;
      });
  }, [narrow]);

  const closeSidebarOnNarrow = useCallback(() => {
    if (narrow) setDrawerOpen(false);
  }, [narrow]);

  const openDialog = useCallback(
    (next: ShellDialog) => {
      closeSidebarOnNarrow();
      setDialog(next);
    },
    [closeSidebarOnNarrow],
  );

  useEffect(() => {
    if (!narrow) setDrawerOpen(false);
  }, [narrow]);

  useShortcuts([
    {
      keys: "mod+k",
      inDialogs: true,
      handler: () => setDialog((d) => (d === "search" ? null : "search")),
    },
    {
      keys: "mod+shift+o",
      handler: () => {
        if (currentRepoId) navigate(`/r/${currentRepoId}`);
      },
    },
    { keys: "mod+shift+s", handler: toggleSidebar },
    { keys: "?", handler: () => setDialog("shortcuts") },
    { keys: "/", handler: () => document.getElementById("composer")?.focus() },
  ]);

  const value: ShellValue = {
    sidebarOpen,
    narrow,
    toggleSidebar,
    closeSidebarOnNarrow,
    openDialog,
    currentRepoId,
  };

  return (
    <ShellContext.Provider value={value}>
      <a
        href="#main"
        className="sr-only-focusable fixed left-3 top-3 z-50 rounded-lg bg-elevated px-3 py-2 text-sm"
      >
        Skip to content
      </a>
      <div className="flex h-[100dvh] overflow-hidden bg-void text-text-primary">
        {!narrow && sidebarOpen && (
          <div className="h-full shrink-0">
            <Sidebar />
          </div>
        )}
        {narrow && sidebarOpen && (
          <div className="fixed inset-0 z-40 flex">
            <div className="animate-in h-full shadow-2xl shadow-black/60">
              <Sidebar />
            </div>
            <button
              type="button"
              aria-label="Close sidebar"
              onClick={() => setDrawerOpen(false)}
              className="h-full flex-1 bg-black/60"
            />
          </div>
        )}
        <main id="main" className="flex min-w-0 flex-1 flex-col">
          <Outlet />
        </main>
      </div>

      <SearchDialog
        open={dialog === "search"}
        onClose={() => setDialog(null)}
        repoId={currentRepoId}
      />
      <ShortcutsDialog
        open={dialog === "shortcuts"}
        onClose={() => setDialog(null)}
      />
      <Dialog
        open={dialog === "add-repo"}
        onClose={() => setDialog(null)}
        title="Add a repository"
        description="Glowfin indexes it on this computer, then answers questions about it."
      >
        <AddRepoForm
          autoFocus
          onCancel={() => setDialog(null)}
          onAdded={(repo) => {
            setDialog(null);
            navigate(`/r/${repo.id}`);
          }}
        />
      </Dialog>
    </ShellContext.Provider>
  );
}
