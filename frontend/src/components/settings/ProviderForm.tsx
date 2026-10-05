// Choose the language model: provider, model, endpoint and API key. Keys are saved in a private
// file on this computer and never shown again; settings fixed by an environment variable or the
// project's .glowfin.toml are shown read-only.

import { useEffect, useId, useState } from "react";
import { Check, ExternalLink, KeyRound, Loader2 } from "lucide-react";

import { useSaveSettings } from "../../hooks/useSettings";
import { PROVIDERS, providerOf, type Provider } from "../../lib/providers";
import type { Settings, SettingsChanges } from "../../lib/types";
import { cn } from "../../lib/utils";

function Locked({ by }: { by: string | undefined }) {
  if (!by) return null;
  return (
    <p className="mt-1.5 text-xs text-[#f0b860]">
      Set by {by}, so it can't be changed here.
    </p>
  );
}

export function ProviderForm({
  settings,
  onSaved,
  submitLabel = "Save",
}: {
  settings: Settings;
  onSaved?: (settings: Settings) => void;
  submitLabel?: string;
}) {
  const ids = useId();
  const save = useSaveSettings();
  const current = providerOf(settings);
  const [provider, setProvider] = useState<Provider>(current);
  const [model, setModel] = useState(settings.generation.llm_model);
  const [baseUrl, setBaseUrl] = useState(settings.generation.base_url ?? "");
  const [key, setKey] = useState("");
  const [saved, setSaved] = useState(false);
  const locked = settings.locked;

  useEffect(() => setSaved(false), [provider, model, baseUrl, key]);

  function choose(next: Provider) {
    setProvider(next);
    if (next.id === current.id) {
      setModel(settings.generation.llm_model);
      setBaseUrl(settings.generation.base_url ?? "");
    } else {
      setModel(next.model);
      setBaseUrl(next.baseUrl ?? "");
    }
    setKey("");
  }

  const keyBackend = provider.backend === "ollama" ? null : provider.backend;
  const keyState = keyBackend ? settings.keys[keyBackend] : null;
  const compatible = provider.backend === "openai-compatible";

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const generation: NonNullable<SettingsChanges["generation"]> = {};
    if (!locked["generation.llm_backend"])
      generation.llm_backend = provider.backend;
    if (!locked["generation.llm_model"] && model.trim())
      generation.llm_model = model.trim();
    // The endpoint only applies to compatible servers; clear it for the others.
    if (!locked["generation.base_url"])
      generation.base_url = compatible ? baseUrl.trim() : "";
    const changes: SettingsChanges = { generation };
    if (key.trim() && keyBackend) {
      changes.api_key = key.trim();
      changes.api_key_backend = keyBackend;
    }
    save.mutate(changes, {
      onSuccess: (next) => {
        setKey("");
        setSaved(true);
        onSaved?.(next);
      },
    });
  }

  const missingKey =
    keyState && !keyState.set && !key.trim() && !provider.keyOptional;

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <fieldset disabled={Boolean(locked["generation.llm_backend"])}>
        <legend className="field-label">Provider</legend>
        <div
          className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3"
          role="radiogroup"
        >
          {PROVIDERS.map((p) => (
            <button
              key={p.id}
              type="button"
              role="radio"
              aria-checked={provider.id === p.id}
              onClick={() => choose(p)}
              className={cn(
                "flex flex-col items-start gap-0.5 rounded-xl border px-3.5 py-2.5 text-left transition-colors disabled:cursor-not-allowed",
                provider.id === p.id
                  ? "border-accent-purple/70 bg-accent-purple/10"
                  : "border-border-default hover:border-border-strong",
              )}
            >
              <span className="flex w-full items-center justify-between text-sm font-medium">
                {p.label}
                {provider.id === p.id && (
                  <Check
                    size={14}
                    className="text-accent-purple"
                    aria-hidden="true"
                  />
                )}
              </span>
              <span className="text-xs text-text-secondary">{p.note}</span>
            </button>
          ))}
        </div>
        <Locked by={locked["generation.llm_backend"]} />
      </fieldset>

      <div className={cn("grid gap-4", compatible && "sm:grid-cols-2")}>
        <div>
          <label htmlFor={`${ids}-model`} className="field-label">
            Model
          </label>
          <input
            id={`${ids}-model`}
            value={model}
            onChange={(e) => setModel(e.target.value)}
            disabled={Boolean(locked["generation.llm_model"])}
            placeholder="The model's name at this provider"
            spellCheck={false}
            autoComplete="off"
            required
            className="field font-mono"
          />
          <Locked by={locked["generation.llm_model"]} />
        </div>
        {compatible && (
          <div>
            <label htmlFor={`${ids}-url`} className="field-label">
              Endpoint
            </label>
            <input
              id={`${ids}-url`}
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              disabled={Boolean(locked["generation.base_url"])}
              placeholder="http://localhost:1234/v1"
              spellCheck={false}
              autoComplete="off"
              type="url"
              required
              className="field font-mono"
            />
            <Locked by={locked["generation.base_url"]} />
          </div>
        )}
      </div>

      {keyState && (
        <div>
          <label
            htmlFor={`${ids}-key`}
            className="field-label flex items-center gap-2"
          >
            API key
            {keyState.set && (
              <span className="rounded-full bg-success/10 px-2 py-px text-[11px] font-normal text-[#7ee2a0]">
                {keyState.source === "environment"
                  ? `From ${keyState.variable}`
                  : "Saved"}
              </span>
            )}
            {provider.keyOptional && !keyState.set && (
              <span className="text-xs font-normal text-text-secondary">
                (if the server needs one)
              </span>
            )}
          </label>
          <div className="relative">
            <KeyRound
              size={15}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-text-secondary"
              aria-hidden="true"
            />
            <input
              id={`${ids}-key`}
              type="password"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              disabled={keyState.source === "environment"}
              placeholder={
                keyState.source === "environment"
                  ? `Set by the ${keyState.variable} environment variable`
                  : keyState.set
                    ? "Paste a new key to replace the saved one"
                    : "Paste your API key"
              }
              autoComplete="off"
              spellCheck={false}
              className="field pl-9 font-mono"
            />
          </div>
          <p className="mt-1.5 text-xs leading-relaxed text-text-secondary">
            Saved only on this computer, in a file only you can read. It's sent
            to {provider.label} with each question and never shown again.
            {provider.keyUrl && (
              <>
                {" "}
                <a
                  href={provider.keyUrl}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex items-center gap-0.5 text-link underline underline-offset-2"
                >
                  Get a key <ExternalLink size={11} aria-hidden="true" />
                </a>
              </>
            )}
          </p>
        </div>
      )}
      {provider.backend === "ollama" && (
        <p className="text-sm text-text-secondary">
          Ollama runs models on this computer, so nothing leaves it. Install
          Ollama, then run{" "}
          <code className="rounded bg-muted px-1 font-mono text-[13px]">
            ollama pull {model || "qwen3:8b"}
          </code>
          .
        </p>
      )}

      {save.isError && (
        <p
          role="alert"
          className="rounded-xl border border-danger/30 bg-danger/5 px-3 py-2 text-sm"
        >
          {save.error.message}
        </p>
      )}

      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending || Boolean(missingKey)}
          className="btn-primary"
        >
          {save.isPending && <Loader2 size={15} className="animate-spin" />}
          {submitLabel}
        </button>
        {missingKey && (
          <span className="text-sm text-text-secondary">
            Paste a key to continue.
          </span>
        )}
        {saved && !save.isPending && (
          <span
            className="flex items-center gap-1.5 text-sm text-[#7ee2a0]"
            role="status"
          >
            <Check size={15} aria-hidden="true" /> Saved. New questions use{" "}
            {model.split("/").pop()}.
          </span>
        )}
      </div>
    </form>
  );
}
