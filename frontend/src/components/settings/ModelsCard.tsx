// The local models (embeddings, reranker, answer checker): whether each is downloaded, and a
// button to download the missing ones with progress. They run on this computer.

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CircleDashed, Download, Loader2 } from "lucide-react";

import { MODELS_KEY, useModels } from "../../hooks/useSettings";
import { streamSSE } from "../../hooks/useSSE";
import { endpoints } from "../../lib/api";
import { formatBytes } from "../../lib/utils";

interface Progress {
  message: string;
  current: number;
  total: number;
}

export function ModelsCard({ onReady }: { onReady?: () => void }) {
  const queryClient = useQueryClient();
  const models = useModels();
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pulling, setPulling] = useState(false);

  async function pull() {
    setPulling(true);
    setError(null);
    try {
      await streamSSE(endpoints.pullModels(), {
        method: "POST",
        onEvent: ({ event, data }) => {
          if (event === "progress") setProgress(data as Progress);
          if (event === "error")
            setError((data as { message: string }).message);
        },
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "The download failed.");
    } finally {
      setPulling(false);
      setProgress(null);
      await queryClient.invalidateQueries({ queryKey: MODELS_KEY });
      const fresh = queryClient.getQueryData<{ ready: boolean }>(MODELS_KEY);
      if (fresh?.ready) onReady?.();
    }
  }

  if (models.isLoading) {
    return <div className="h-24 animate-pulse rounded-xl bg-muted/50" />;
  }
  if (models.isError || !models.data) {
    return (
      <p className="text-sm text-danger">Couldn't read the model status.</p>
    );
  }

  const { models: rows, ready } = models.data;
  const percent = progress?.total
    ? Math.round((progress.current / progress.total) * 100)
    : null;

  return (
    <div className="flex flex-col gap-3">
      <ul className="divide-y divide-border-subtle rounded-xl border border-border-subtle">
        {rows.map((m) => (
          <li
            key={m.name}
            className="flex items-center gap-3 px-3.5 py-2.5 text-sm"
          >
            {m.ready ? (
              <CheckCircle2
                size={16}
                className="shrink-0 text-success"
                aria-label="Downloaded"
              />
            ) : (
              <CircleDashed
                size={16}
                className="shrink-0 text-text-secondary"
                aria-label="Not downloaded"
              />
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate font-mono text-[13px] text-text-primary">
                {m.name}
              </span>
              <span className="text-xs text-text-secondary">{m.role}</span>
            </span>
            <span className="shrink-0 text-xs text-text-secondary">
              {m.ready ? formatBytes(m.bytes) : "Not downloaded"}
            </span>
          </li>
        ))}
      </ul>

      {pulling && (
        <div role="status" aria-live="polite">
          <div className="mb-1.5 flex justify-between text-[13px] text-text-soft">
            <span className="truncate">
              {progress?.message ?? "Starting the download"}
            </span>
            {progress?.total ? (
              <span className="shrink-0 text-text-secondary">
                {progress.current} of {progress.total}
              </span>
            ) : null}
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-border-subtle">
            <div
              className="h-full rounded-full bg-accent-grad transition-all duration-500"
              style={{ width: `${Math.max(percent ?? 0, 4)}%` }}
            />
          </div>
        </div>
      )}
      {error && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger/5 px-3 py-2 text-sm"
        >
          {error}
        </p>
      )}

      {ready ? (
        <p className="text-sm text-text-secondary">
          All local models are ready. They run on this computer; your code isn't
          sent anywhere to search it.
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={pull}
            disabled={pulling}
            className="btn-primary"
          >
            {pulling ? (
              <Loader2 size={15} className="animate-spin" />
            ) : (
              <Download size={15} />
            )}
            {pulling ? "Downloading…" : "Download the models"}
          </button>
          <span className="text-xs text-text-secondary">
            About 1 GB, downloaded once. After that, searching and checking work
            offline.
          </span>
        </div>
      )}
    </div>
  );
}
