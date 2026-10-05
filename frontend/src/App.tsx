import { Loader2 } from "lucide-react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";

import { AppShell } from "./components/shell/AppShell";
import { PageHeader } from "./components/shell/PageHeader";
import { useRepo, useRepos } from "./hooks/useRepos";
import { readPref } from "./lib/storage";
import { ChatPage } from "./pages/ChatPage";
import { DriftReport } from "./pages/DriftReport";
import { ReposPage } from "./pages/ReposPage";
import { SettingsPage } from "./pages/SettingsPage";
import { WelcomePage } from "./pages/WelcomePage";
import { ChatStreamsProvider } from "./state/ChatStreamsProvider";

/** "/": setup on first run, else the last repository opened (or the first one). */
function Home() {
  const repos = useRepos();
  if (repos.isLoading) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Loader2
          size={22}
          className="animate-spin text-text-secondary"
          aria-label="Loading"
        />
      </div>
    );
  }
  const list = repos.data ?? [];
  if (list.length === 0) return <Navigate to="/welcome" replace />;
  const last = readPref<string | null>("lastRepo", null);
  const target =
    list.find((r) => r.id === last) ??
    list.find((r) => r.status === "ready") ??
    list[0];
  return <Navigate to={`/r/${target.id}`} replace />;
}

function DriftPage() {
  const { repoId } = useParams<{ repoId: string }>();
  const { data: repo } = useRepo(repoId);
  return (
    <>
      <PageHeader title="Doc drift" subtitle={repo?.name} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <DriftReport />
      </div>
    </>
  );
}

/** Addresses from earlier versions of the app. */
function Legacy({ to }: { to: "chat" | "drift" }) {
  const { repoId } = useParams<{ repoId: string }>();
  return (
    <Navigate
      to={to === "chat" ? `/r/${repoId}` : `/r/${repoId}/drift`}
      replace
    />
  );
}

export default function App() {
  return (
    <ChatStreamsProvider>
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/" element={<Home />} />
          <Route path="/welcome" element={<WelcomePage />} />
          <Route path="/repos" element={<ReposPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/r/:repoId" element={<ChatPage />} />
          <Route path="/r/:repoId/c/:conversationId" element={<ChatPage />} />
          <Route path="/r/:repoId/drift" element={<DriftPage />} />
          <Route path="/repos/:repoId/chat" element={<Legacy to="chat" />} />
          <Route path="/repos/:repoId/drift" element={<Legacy to="drift" />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </ChatStreamsProvider>
  );
}
