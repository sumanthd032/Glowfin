// Shared TypeScript types mirroring the FastAPI backend contracts (see src/glowfin/api).

export type RepoStatus = "pending" | "indexing" | "ready" | "error";

export interface Repo {
  id: string;
  name: string;
  source: string;
  status: RepoStatus;
  head_sha: string | null;
  num_files: number;
  num_chunks: number;
  languages: string[];
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface AddRepoRequest {
  name?: string;
  path?: string;
  url?: string;
}

// --- Ask SSE events ----------------------------------------------------------

export interface Citation {
  file: string;
  start: number;
  end: number;
  symbol: string | null;
}

export type GroundingVerdict = "high" | "medium" | "low" | "none";

export interface SentenceCheck {
  text: string;
  score: number;
  label: "verified" | "weak" | "unsupported";
}

export interface Grounding {
  score: number;
  verdict: GroundingVerdict;
  sentences?: SentenceCheck[];
}

// Tokens an answer cost (from the `usage` event).
export interface Usage {
  prompt_tokens: number;
  cached_tokens: number;
  completion_tokens: number;
  calls: number;
  cached_answer?: boolean;
}

export type AskErrorType =
  | "not_found"
  | "validation_failed"
  | "llm_error"
  | "rate_limited"
  | "llm_unconfigured"
  | "llm_model_unavailable";

export type AskEvent =
  | { event: "token"; data: { text: string } }
  | { event: "citation"; data: Citation }
  | { event: "grounding"; data: Grounding }
  | { event: "done"; data: { total_citations: number } }
  | { event: "error"; data: { message: string; type: AskErrorType } };

// --- Index SSE events --------------------------------------------------------

export interface IndexProgressEvent {
  stage: string; // "scan" | "parse" | "embed" | "store" | "done" | "error"
  message: string;
  current?: number;
  total?: number;
  eta_seconds?: number | null; // while embedding: estimated seconds left
}

// --- Drift -------------------------------------------------------------------

export type DriftStatus = "supported" | "contradicted" | "stale" | "not_found";

/** Which check decided: names and values need no LLM; claims were judged by the LLM. */
export type DriftKind = "reference" | "value" | "claim";

export interface DriftFinding {
  claim: string;
  doc_file: string;
  doc_line: number;
  status: DriftStatus;
  score: number;
  code_file: string | null;
  code_start: number | null;
  code_end: number | null;
  code_symbol: string | null;
  code_excerpt: string;
  /** One-line explanation of the verdict (empty for older reports). */
  reason?: string;
  kind?: DriftKind;
  /** The name or value the code has instead ("did you mean"). */
  suggestion?: string | null;
  /** The name or key a reference or value check is about. */
  subject?: string | null;
  /** Identity across runs (independent of the line), used to suppress a finding. */
  fingerprint?: string;
  suppressed?: boolean;
}

export interface DriftReport {
  repo: string;
  counts: Record<DriftStatus, number> & { suppressed?: number };
  has_contradictions: boolean;
  findings: DriftFinding[];
  /** Something that went differently, e.g. no LLM was available for part of the run. */
  notice?: string;
}

/** Progress while a drift check runs (`progress` events of the drift stream). */
export interface DriftProgressEvent {
  stage: "references" | "values" | "claims" | "done" | string;
  message: string;
  current: number;
  total: number;
}

// --- Chat (client-side view model) -------------------------------------------

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  grounding: Grounding | null;
  error: string | null;
  streaming: boolean;
  status?: string | null; // latest progress message while the answer is on its way
  notice?: string | null;
  usage?: Usage | null;
}
