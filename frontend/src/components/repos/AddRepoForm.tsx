// Add a repository: a folder on this computer (optionally at a tag, branch or commit) or a git
// URL to clone. Indexing starts on the server right away.

import { useId, useState } from "react";
import { FolderOpen, Globe, Loader2 } from "lucide-react";

import { useAddRepo } from "../../hooks/useRepos";
import type { Repo } from "../../lib/types";
import { cn } from "../../lib/utils";

type Source = "path" | "url";

export function AddRepoForm({
  onAdded,
  onCancel,
  autoFocus,
}: {
  onAdded: (repo: Repo) => void;
  onCancel?: () => void;
  autoFocus?: boolean;
}) {
  const add = useAddRepo();
  const ids = useId();
  const [source, setSource] = useState<Source>("path");
  const [location, setLocation] = useState("");
  const [name, setName] = useState("");
  const [ref, setRef] = useState("");

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const value = location.trim();
    if (!value) return;
    add.mutate(
      {
        ...(source === "path" ? { path: value } : { url: value }),
        name: name.trim() || undefined,
        ref: source === "path" ? ref.trim() || undefined : undefined,
      },
      { onSuccess: onAdded },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <div
        role="radiogroup"
        aria-label="Where the code is"
        className="grid grid-cols-2 gap-2"
      >
        {(
          [
            ["path", "Folder on this computer", FolderOpen],
            ["url", "Git URL to clone", Globe],
          ] as const
        ).map(([value, label, Icon]) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={source === value}
            onClick={() => setSource(value)}
            className={cn(
              "flex min-h-[44px] items-center gap-2 rounded-xl border px-3 text-left text-sm transition-colors",
              source === value
                ? "border-accent-purple/70 bg-accent-purple/10 text-text-primary"
                : "border-border-default text-text-soft hover:border-border-strong",
            )}
          >
            <Icon size={16} aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      <div>
        <label htmlFor={`${ids}-loc`} className="field-label">
          {source === "path" ? "Path to the folder" : "Clone URL"}
        </label>
        <input
          id={`${ids}-loc`}
          value={location}
          onChange={(e) => setLocation(e.target.value)}
          placeholder={
            source === "path"
              ? "~/code/my-project"
              : "https://github.com/owner/project.git"
          }
          autoFocus={autoFocus}
          spellCheck={false}
          autoComplete="off"
          required
          className="field font-mono"
        />
        <p className="mt-1.5 text-xs text-text-secondary">
          {source === "path"
            ? "The folder is read in place; nothing is copied. Files in .glowfinignore are skipped."
            : "Cloned into Glowfin's data folder. https://, ssh:// and git@host:path URLs work."}
        </p>
      </div>

      <div className={cn("grid gap-3", source === "path" && "sm:grid-cols-2")}>
        <div>
          <label htmlFor={`${ids}-name`} className="field-label">
            Name{" "}
            <span className="font-normal text-text-secondary">(optional)</span>
          </label>
          <input
            id={`${ids}-name`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="From the folder or URL"
            autoComplete="off"
            className="field"
          />
        </div>
        {source === "path" && (
          <div>
            <label htmlFor={`${ids}-ref`} className="field-label">
              Version{" "}
              <span className="font-normal text-text-secondary">
                (optional)
              </span>
            </label>
            <input
              id={`${ids}-ref`}
              value={ref}
              onChange={(e) => setRef(e.target.value)}
              placeholder="Tag, branch or commit"
              spellCheck={false}
              autoComplete="off"
              className="field font-mono"
            />
          </div>
        )}
      </div>

      {add.isError && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger/5 px-3 py-2 text-sm"
        >
          {add.error.message}
        </p>
      )}

      <div className="flex justify-end gap-2">
        {onCancel && (
          <button type="button" onClick={onCancel} className="btn-secondary">
            Cancel
          </button>
        )}
        <button
          type="submit"
          disabled={add.isPending || !location.trim()}
          className="btn-primary"
        >
          {add.isPending && <Loader2 size={15} className="animate-spin" />}
          {add.isPending
            ? source === "url"
              ? "Cloning…"
              : "Adding…"
            : "Add and index"}
        </button>
      </div>
    </form>
  );
}
