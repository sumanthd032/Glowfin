// The app's frame: the top bar, the routed page, the code drawer that slides in from the right,
// the app-wide dialogs (command bar, all briefs, add a repository, shortcuts) and the shortcuts
// that work everywhere.

import { useCallback, useEffect, useMemo, useState } from "react";
import { Outlet, useNavigate, useParams } from "react-router-dom";

import { useMediaQuery } from "../../hooks/useMediaQuery";
import { useRepos } from "../../hooks/useRepos";
import { useShortcuts } from "../../hooks/useShortcuts";
import type { BriefsNav, MapNav } from "../../lib/nav";
import { readPref, writePref } from "../../lib/storage";
import {
  ShellContext,
  type DrawerState,
  type PaletteSeed,
  type ShellDialog,
  type ShellValue,
} from "../../state/shell";
import { BriefHistory } from "../briefs/BriefHistory";
import { CodePanel } from "../code/CodePanel";
import { AddRepoForm } from "../repos/AddRepoForm";
import { Dialog } from "../ui/Dialog";
import { CommandPalette } from "./CommandPalette";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { TopBar } from "./TopBar";

export function AppShell() {
  const navigate = useNavigate();
  const { repoId } = useParams();
  const repos = useRepos();
  const narrow = useMediaQuery("(max-width: 899px)");
  const [dialog, setDialog] = useState<ShellDialog>(null);
  const [seed, setSeed] = useState<PaletteSeed | null>(null);
  const [drawer, setDrawer] = useState<DrawerState | null>(null);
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

  // Another repository's code doesn't stay open.
  useEffect(() => setDrawer(null), [currentRepoId]);

  const openDialog = useCallback(
    (next: ShellDialog, paletteSeed?: PaletteSeed) => {
      setSeed(paletteSeed ?? null);
      setDialog(next);
    },
    [],
  );
  const openDrawer = useCallback((next: DrawerState) => setDrawer(next), []);
  const closeDrawer = useCallback(() => setDrawer(null), []);
  const setDrawerIndex = useCallback(
    (index: number) => setDrawer((d) => (d ? { ...d, index } : d)),
    [],
  );

  const base = currentRepoId ? `/r/${currentRepoId}` : null;
  useShortcuts([
    {
      keys: "mod+k",
      inDialogs: true,
      handler: () => setDialog((d) => (d === "palette" ? null : "palette")),
    },
    {
      keys: "mod+shift+o",
      handler: () => {
        if (base) navigate(base);
      },
    },
    { keys: "?", handler: () => setDialog("shortcuts") },
    { keys: "g b", handler: () => (base ? navigate(base) : false) },
    { keys: "g t", handler: () => (base ? navigate(`${base}/tours`) : false) },
    { keys: "g m", handler: () => (base ? navigate(`${base}/map`) : false) },
    { keys: "g d", handler: () => (base ? navigate(`${base}/drift`) : false) },
    { keys: "g h", handler: () => (base ? setDialog("history") : false) },
    { keys: "g s", handler: () => navigate("/settings") },
    { keys: "g r", handler: () => navigate("/repos") },
    {
      keys: "escape",
      inFields: true,
      handler: () => {
        if (!drawer) return false;
        setDrawer(null);
      },
    },
    {
      keys: "[",
      handler: () => {
        if (!drawer || drawer.spans.length < 2) return false;
        setDrawerIndex(
          (drawer.index - 1 + drawer.spans.length) % drawer.spans.length,
        );
      },
    },
    {
      keys: "]",
      handler: () => {
        if (!drawer || drawer.spans.length < 2) return false;
        setDrawerIndex((drawer.index + 1) % drawer.spans.length);
      },
    },
  ]);

  const value: ShellValue = {
    narrow,
    openDialog,
    currentRepoId,
    drawer,
    openDrawer,
    setDrawerIndex,
    closeDrawer,
  };

  return (
    <ShellContext.Provider value={value}>
      <a
        href="#main"
        className="sr-only-focusable fixed left-3 top-3 z-50 rounded-lg bg-elevated px-3 py-2 text-sm"
      >
        Skip to content
      </a>
      <div className="flex h-[100dvh] flex-col overflow-hidden bg-void text-text-primary">
        <TopBar />
        <main id="main" className="flex min-h-0 flex-1 flex-col">
          <Outlet />
        </main>
      </div>

      {drawer && currentRepoId && (
        <div
          className="fixed inset-0 z-40 flex justify-end bg-black/45"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setDrawer(null);
          }}
        >
          <div className="animate-drawer h-full w-full max-w-[600px] shadow-2xl shadow-black/60">
            <CodePanel
              repoId={currentRepoId}
              spans={drawer.spans}
              index={drawer.index}
              noun={drawer.noun}
              note={drawer.note}
              onIndex={setDrawerIndex}
              onClose={() => setDrawer(null)}
              onAskAbout={(span) => {
                setDrawer(null);
                navigate(`/r/${currentRepoId}`, {
                  state: {
                    focus: {
                      file: span.file,
                      line: span.start,
                      label: span.symbol ?? `${span.file}:${span.start}`,
                    },
                  } satisfies BriefsNav,
                });
              }}
              onCallFlow={(span) => {
                setDrawer(null);
                navigate(`/r/${currentRepoId}/map`, {
                  state: {
                    calls: {
                      file: span.file,
                      line: span.start,
                      label: span.symbol ?? `${span.file}:${span.start}`,
                    },
                  } satisfies MapNav,
                });
              }}
            />
          </div>
        </div>
      )}

      {/* Mounted only while open, so every open starts from a clean query and results. */}
      {dialog === "palette" && (
        <CommandPalette open onClose={() => setDialog(null)} seed={seed} />
      )}
      <BriefHistory
        open={dialog === "history"}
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
