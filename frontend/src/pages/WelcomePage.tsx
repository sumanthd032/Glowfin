// First-run setup: choose a language model, download the local models, add a repository. Each
// step shows when it's done; the first unfinished one is open.

import { useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Check, ChevronDown } from "lucide-react";

import { GlowfinMark } from "../components/GlowfinMark";
import { AddRepoForm } from "../components/repos/AddRepoForm";
import { ModelsCard } from "../components/settings/ModelsCard";
import { ProviderForm } from "../components/settings/ProviderForm";
import { SidebarToggle } from "../components/shell/SidebarToggle";
import { useRepos } from "../hooks/useRepos";
import { useModels, useSettings } from "../hooks/useSettings";
import { providerOf } from "../lib/providers";
import { cn } from "../lib/utils";

type Step = "model" | "models" | "repo";

function StepCard({
  n,
  title,
  summary,
  done,
  open,
  onToggle,
  children,
}: {
  n: number;
  title: string;
  summary: ReactNode;
  done: boolean;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
}) {
  return (
    <section className="card overflow-hidden" aria-labelledby={`step-${n}`}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full items-center gap-4 px-5 py-4 text-left hover:bg-elevated/50"
      >
        <span
          className={cn(
            "flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
            done ? "bg-success/15 text-[#7ee2a0]" : "bg-muted text-text-soft",
          )}
          aria-hidden="true"
        >
          {done ? <Check size={16} /> : n}
        </span>
        <span className="min-w-0 flex-1">
          <span id={`step-${n}`} className="block text-[15px] font-medium">
            {title}
            {done && <span className="sr-only"> (done)</span>}
          </span>
          <span className="block text-sm text-text-secondary">{summary}</span>
        </span>
        <ChevronDown
          size={16}
          aria-hidden="true"
          className={cn(
            "shrink-0 text-text-secondary transition-transform",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div className="animate-in border-t border-border-subtle px-5 py-5">
          {children}
        </div>
      )}
    </section>
  );
}

export function WelcomePage() {
  const navigate = useNavigate();
  const settings = useSettings();
  const models = useModels();
  const repos = useRepos();
  // null: open the first unfinished step; "none": the user closed them all.
  const [chosen, setChosen] = useState<Step | "none" | null>(null);

  const modelDone = Boolean(settings.data?.llm_ready);
  const modelsDone = Boolean(models.data?.ready);
  const repoDone = (repos.data?.length ?? 0) > 0;
  const firstOpen: Step = !modelDone
    ? "model"
    : !modelsDone
      ? "models"
      : "repo";
  const open = chosen ?? firstOpen;
  const toggle = (step: Step) => setChosen(open === step ? "none" : step);
  const firstRepo = repos.data?.[0];

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="px-3 pt-2.5">
        <SidebarToggle />
      </div>
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6 px-4 pb-16 pt-6 sm:px-6">
        <div className="flex flex-col items-center gap-3 text-center">
          <GlowfinMark size={56} />
          <h1 className="font-display text-3xl font-medium tracking-tight">
            Welcome to Glowfin
          </h1>
          <p className="max-w-md text-[15px] leading-relaxed text-text-secondary">
            Ask questions about any repository and get answers taken only from
            its code, with every sentence linked to the lines that back it.
            Three steps to get started.
          </p>
        </div>

        {settings.data && models.data && (
          <div className="flex flex-col gap-3">
            <StepCard
              n={1}
              title="Choose a language model"
              summary={
                modelDone
                  ? `${providerOf(settings.data).label} · ${
                      settings.data.generation.llm_model
                    }`
                  : "Groq and Gemini have free tiers. Ollama runs on this computer."
              }
              done={modelDone}
              open={open === "model"}
              onToggle={() => toggle("model")}
            >
              <ProviderForm
                settings={settings.data}
                submitLabel="Save and continue"
                onSaved={(next) => {
                  if (next.llm_ready) setChosen(null);
                }}
              />
            </StepCard>
            <StepCard
              n={2}
              title="Download the local models"
              summary={
                modelsDone
                  ? "Search, ranking and checking models are ready"
                  : "Search and answer checking run on this computer"
              }
              done={modelsDone}
              open={open === "models"}
              onToggle={() => toggle("models")}
            >
              <ModelsCard onReady={() => setChosen(null)} />
            </StepCard>
            <StepCard
              n={3}
              title="Add a repository"
              summary={
                repoDone
                  ? `${repos.data?.length} added`
                  : "A folder on this computer or a git URL"
              }
              done={repoDone}
              open={open === "repo"}
              onToggle={() => toggle("repo")}
            >
              <AddRepoForm onAdded={(repo) => navigate(`/r/${repo.id}`)} />
            </StepCard>
          </div>
        )}

        <p className="text-center text-sm text-text-secondary">
          {firstRepo ? (
            <Link
              to={`/r/${firstRepo.id}`}
              className="text-link underline underline-offset-2"
            >
              Go to {firstRepo.name}
            </Link>
          ) : (
            <>
              Prefer the terminal? Run{" "}
              <code className="rounded bg-muted px-1.5 py-0.5 font-mono text-[13px]">
                glowfin --help
              </code>{" "}
              to see the commands.
            </>
          )}
        </p>
      </div>
    </div>
  );
}
