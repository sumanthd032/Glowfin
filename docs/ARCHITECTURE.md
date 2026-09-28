# Architecture

## System Overview

Glowfin has three distinct operational modes sharing the same storage layer:

| Mode | Trigger | Flow |
|---|---|---|
| **Index** | `glowfin index <path>` or UI "Add Repo" | walk → parse → embed → store |
| **Ask** | `glowfin ask "..."` or UI chat | retrieve → generate → verify → stream |
| **Drift** | `glowfin drift` or UI "Run Drift Check" | compare docs vs code → entailment → report |

```mermaid
flowchart TB
    Browser["🖥️ Browser: React SPA<br/>RepoManager · Chat · DriftReport"]
    Browser <-->|"HTTP requests / SSE stream"| Server

    subgraph App["FastAPI server (server.py) · single process · localhost:8000"]
        Server["API routers + AppState<br/>(config, storage handles, local models loaded once)"]

        subgraph Ingest["Ingestion (index time)"]
            direction LR
            ING["walker → parser → chunker →<br/>graph → embedder + BM25"]
        end

        subgraph Retrieve["Retrieval (query time)"]
            direction LR
            RET["hybrid (dense + BM25) → RRF →<br/>reranker → graph expander"]
        end

        subgraph Gen["Generation + Verification"]
            direction LR
            GEN["grounded prompt → LLM →<br/>citation validator → grounding scorer"]
        end

        subgraph Drift["Drift detector (drift mode)"]
            direction LR
            DRF["claim extractor → rerank →<br/>LLM verdict + evidence → report"]
        end
    end

    subgraph Storage["💾 Local storage: ~/.glowfin/&lt;repo_id&gt;/"]
        direction LR
        Lance[("LanceDB<br/>vectors")]
        BM[("BM25 index<br/>pickle")]
        SQLite[("SQLite<br/>metadata + graph")]
    end

    Server --> Ingest
    Server --> Retrieve
    Server --> Gen
    Server --> Drift

    Ingest -->|"writes"| Storage
    Retrieve -->|"reads"| Storage
    Drift -->|"reads"| Storage
    Retrieve --> Gen
```

> Both the web endpoints and the CLI construct the same `AppState` (`src/glowfin/api/engine.py`)
> and call the same orchestration functions, so the CLI and server behave identically.

---

## Layer 1: Web Interface

### Browser (React frontend)
Three pages served as a single-page application:
- **Repo Manager**: add a repo by GitHub URL or local path, view all indexed repos, monitor
  indexing progress via SSE stream.
- **Chat**: select a repo, ask questions, see streaming answers with inline citations and a
  grounding score ring.
- **Drift Report**: view the latest drift report for a repo, filter by severity
  (supported / contradicted / not found).

### FastAPI server (`src/glowfin/server.py`)
- Mounts all API routers under `/api/`
- Serves the React build (`frontend/dist/`) as static files at `/`
- Refuses cross-site requests and unknown `Host` headers (`api/security.py`); optional API token
- Background tasks for indexing and drift detection (FastAPI `BackgroundTasks`)

### Streaming (SSE)
All long-running operations use Server-Sent Events (SSE) via `sse-starlette`:
- Index progress: `event: progress data: {"file": "...", "done": 23, "total": 847}`
- Ask stream: token events → citation event → grounding event → done
- Drift progress: `event: claim data: {"claim": "...", "status": "checking", "total": 45}`

---

## Layer 2: Ingestion Pipeline

All ingestion is managed through `src/glowfin/ingestion/`. The pipeline is run in a background
task; progress is streamed to the frontend via SSE.

### walker.py: Git walker
- In a git checkout, lists candidate files with `git ls-files --cached --others
  --exclude-standard`, so `.gitignore`, nested ignore files and `.git/info/exclude` apply;
  outside git it walks the filesystem
- Applies `.glowfinignore` patterns (plus built-in defaults) via `utils/ignore.py` before any
  file is read
- Skips binary files, files over 1 MB, and minified or generated files (any line over 2,000
  characters)
- Yields `(file_path, language, content)` tuples

### parser.py: Tree-sitter AST parser
- Loads the appropriate tree-sitter grammar for each language (auto-detected by extension)
- Supported: Python, Go, JavaScript, TypeScript, Rust, C, C++, Java
- Parses the file into an AST and walks it to extract semantic units:
  - Functions / methods (with signature, docstring, body)
  - Classes / structs / interfaces (the whole class, plus each method as its own chunk)
  - `module` chunks for top-level code outside every symbol: module docstrings, constants,
    configuration tables and prompt templates (about a third of a typical file)
- Returns `List[ParsedChunk]` where each chunk has: `file_path`, `symbol_name`, `symbol_type`,
  `signature`, `docstring`, `body`, `start_line`, `end_line`, `language`

### chunker.py: Semantic chunker
- Receives `ParsedChunk` objects from the parser
- If a chunk's token count exceeds `max_chunk_tokens` (default 512), slides within it with
  `chunk_overlap_tokens` overlap, and never cuts at a line that is inside a nested block
- Chunks below a minimum size (default 8 tokens) are discarded (empty functions, stubs)
- Returns `List[IndexChunk]`: final chunks ready for embedding

### graph.py: Symbol graph builder
- Walks all parsed chunks and extracts:
  - Function calls (callers → callees)
  - Import relationships (importer → imported module/symbol)
  - Interface implementations
- Builds a directed `networkx.DiGraph` with nodes = symbol IDs, edges labelled by relationship type
- The graph is built once per file during indexing and merged into the global graph in storage

### embedder.py: Dense embedder
- Runs `jinaai/jina-embeddings-v2-base-code` on ONNX Runtime (`glowfin/models/`)
- Embeds each chunk's `signature + docstring + body` (truncated at 1024 tokens)
- Maintains a disk cache keyed by `sha256(content + model_name)`, so unchanged chunks are never
  re-embedded
- Returns `np.ndarray` of shape `(n_chunks, 768)`

### bm25.py: BM25 index builder
- Tokenises each chunk (simple whitespace + CamelCase split for identifiers)
- Builds a `rank_bm25.BM25Okapi` index
- Serialises to disk with `pickle` alongside the chunk IDs for retrieval mapping

---

## Layer 3: Storage

All data is stored in `~/.glowfin/<repo_id>/` by default.

### vector.py: LanceDB
- One LanceDB table per repo: `chunks`
- Schema: `chunk_id`, `file_path`, `symbol_name`, `symbol_type`, `language`, `start_line`,
  `end_line`, `embedding` (float32 vector), `body_preview` (first 200 chars)
- Supports ANN search with `metric="cosine"` and a `top_k` filter
- Also used as the source for BM25 (chunks are retrieved by ID from LanceDB after BM25 ranks them)

### metadata.py: SQLite
Tables:
```sql
repos (id, name, url, local_path, indexed_commit_sha, indexed_at, status, chunk_count)
files (id, repo_id, path, language, last_modified, chunk_count)
```
- Used to track indexing state, enable incremental re-indexing, and power the repo list in the UI

### graph.py: NetworkX + SQLite
- The symbol graph (`networkx.DiGraph`) is serialised to SQLite as an adjacency list:
  ```sql
  graph_edges (repo_id, source_symbol, target_symbol, relationship, file_path)
  ```
- Loaded into memory as a NetworkX graph on server startup (or lazy-loaded per repo)

---

## Layer 4: Retrieval Engine

### hybrid.py: RRF fusion
- Runs **dense retrieval** (LanceDB ANN, top-K=20) and **BM25 retrieval** (top-K=20) in parallel
- Fuses results with **Reciprocal Rank Fusion**:
  ```
  RRF_score(d) = Σ 1 / (k + rank_i(d))   where k=60
  ```
- Returns top-K=20 fused candidates ordered by RRF score
- Before dense retrieval, applies **HyDE** (Hypothetical Document Embedding): asks the LLM to
  generate a short hypothetical code snippet that would answer the query, then embeds that
  instead of the raw query string. This dramatically improves recall for natural-language queries
  against code.

### reranker.py: Cross-encoder
- Runs `cross-encoder/ms-marco-MiniLM-L-6-v2` on ONNX Runtime (`glowfin/models/`)
- Scores each (query, chunk) pair with the cross-encoder
- Returns top-K=8 re-ranked candidates

### expander.py: Graph expansion
- For each of the top-K=8 reranked chunks, looks up the symbol in the NetworkX graph
- Retrieves immediate callers and callees (1-hop neighbours, bounded to avoid explosion)
- Fetches those additional chunks from LanceDB
- Deduplicates and returns the expanded context window (≤ 12 chunks total)

---

## Layer 5: Generation + Verification

### prompt.py: Grounded system prompt
- `select_context` turns the ranked chunks into excerpts: chunks already covered by an earlier
  excerpt are skipped, chunks over 80 lines are trimmed, and the total stays within
  `max_context_tokens` (default 3,000) so a question fits free-tier rate limits
- Each excerpt is shown with line numbers under a `### [file:start-end]` header
- The system prompt tells the LLM to answer **only** from the excerpts, in 2 to 6 sentences of
  prose, ending every sentence with the narrowest `[file:start-end]` citation that supports it
- If the excerpts don't contain the answer, the LLM replies `NOT_FOUND_IN_CODEBASE`, which the
  engine turns into a structured `not_found` error

### llm/base.py: BaseLLMClient
Abstract base class with a single required method:
```python
async def stream(self, messages: list[dict], system: str) -> AsyncIterator[str]
```
Implementations: `AnthropicClient`, `OpenAIClient` (and `GroqClient`, which points it at Groq),
`OllamaClient`

### validator.py: Citation validator
After the LLM produces an answer:
1. Split it into sentences (`split_answer`); a dot only ends a sentence when whitespace follows,
   so `validator.py` or `0.5` never split one, and a citation after the full stop belongs to the
   sentence before it
2. For each citation: open the file on disk (never outside the repository) and check the line
   range exists
3. Check each citation lies inside an excerpt the model was actually shown
4. Check every claim sentence carries at least one citation
5. On any failure, regenerate (up to `max_retries`, default 2) with the list of problems as
   feedback. If the last attempt's only problem is uncited filler, those sentences are dropped
6. If every attempt fails: return a structured error with `type: "validation_failed"`

### scorer.py: Grounding scorer
- Loads `cross-encoder/nli-deberta-v3-small`
- For each answer sentence (citations stripped), runs NLI against the exact lines that sentence
  cites and takes the best entailment probability
- Identifier evidence: the share of code identifiers the sentence names (`backticks`,
  `snake_case`, `camelCase`) that literally appear in its cited lines. NLI models are trained on
  prose and miss support that is obvious in code; a symbol missing from the cited lines flags a
  hallucinated or misattributed claim
- A sentence that names identifiers scores the mean of the two signals, otherwise NLI alone; the
  answer scores the mean over sentences
- Returns `{"score": float, "verdict": "high"|"medium"|"low"|"none", "below_threshold": bool}`
  - high: ≥ 0.75   medium: ≥ 0.5   low: ≥ 0.25   none: < 0.25
  - `below_threshold` compares the score with `grounding_threshold`; the CLI warns when it's set
- The score is streamed to the frontend as the final SSE event before `done`

---

## Drift Detection Mode

```mermaid
flowchart LR
    D(["glowfin drift --repo &lt;id&gt; [--ci]"]) --> Ext["extractor.py<br/>LLM extracts DocClaims<br/>from README / docs / docstrings"]
    Ext -->|"per claim"| Ret["hybrid retriever + reranker<br/>find related code"]
    Ret -->|"nothing relevant"| NF["not_found"]
    Ret --> Judge{"checker.py<br/>LLM verdict + evidence lines"}
    Judge -->|"supported"| Sup["supported"]
    Judge -->|"contradicted, with evidence"| Con["contradicted"]
    Judge -->|"not addressed / no evidence"| NF
    Sup --> Rep["reporter.py<br/>markdown + JSON report"]
    Con --> Rep
    NF --> Rep
    Rep -->|"--ci & any contradicted"| Exit["exit code 1"]
```

### extractor.py: Claim extractor
- Scans the repo's documentation files (`.md`, `.rst`, `.txt`) using the same file discovery
  as indexing, skipping changelogs, contributing guides, codes of conduct, licences and
  `.github/` templates
- Uses the LLM to extract checkable claims (defaults, config keys, CLI flags, endpoints,
  behaviour) from across each document, ignoring setup steps, contributor workflow and
  marketing. The number of claims scales with the document's length (8 to 30):
  ```json
  {"claim": "the default timeout is 30s", "doc_file": "README.md", "doc_line": 42}
  ```

### checker.py: Drift checker
For each extracted claim:
1. Retrieve 20 candidates with the hybrid retriever and rerank them with the cross-encoder
2. If no chunk clears the relevance threshold (a cross-encoder score of -1): `status =
   "not_found"` (no LLM call). Unrelated code can never "contradict" a claim
3. Show the top 3 relevant excerpts, line-numbered, to the LLM, which returns a verdict
   (`supported` / `contradicted` / `not_addressed`), the evidence lines and a one-line reason
4. Evidence lines are clipped to the excerpts; a contradiction whose evidence doesn't overlap
   any excerpt is downgraded to `not_found`
5. If the LLM reply can't be parsed, fall back to NLI (`nli-deberta-v3-small`) over the relevant
   excerpts, with a high bar (≥ 0.8) for calling a claim contradicted

### reporter.py: Report generator
- Collects all claims with their status
- Generates a structured markdown report:
  ```markdown
  ## Contradicted claims (3)
  | Doc location | Claim | Code location | Code says |
  |---|---|---|---|
  | README.md:42 | default timeout is 30s | pkg/config.go:17 | timeout = 10 * time.Second |
  ```
- `--ci` flag: if any `contradicted` findings exist, exit code 1 (for CI pipelines)

---

## Data Flow Diagrams

### Index time

```mermaid
flowchart LR
    Start(["glowfin index ./myrepo"]) --> Walker["walker.py<br/>git walk + .glowfinignore"]
    Walker -->|"(file, lang, content)"| Parser["parser.py<br/>tree-sitter AST"]
    Parser -->|"ParsedChunk"| Chunker["chunker.py<br/>semantic + safe sub-chunking"]
    Chunker -->|"IndexChunk"| Embedder["embedder.py<br/>jina-v2-code (cached)"]
    Chunker -->|"IndexChunk"| BM25["bm25.py<br/>CamelCase tokenizer"]
    Parser -->|"call / import edges"| Graph["graph.py<br/>NetworkX DiGraph"]

    Embedder --> Lance[("LanceDB<br/>vectors")]
    BM25 --> BMI[("BM25 index")]
    Graph --> SG[("SQLite graph")]
    Walker -.->|"commit SHA, chunk count"| Meta[("SQLite repos/files")]
```

### Query time

```mermaid
flowchart TB
    Q(["User question"]) --> HyDE["HyDE expansion<br/>hypothetical code snippet"]

    HyDE --> Dense["dense retrieval<br/>LanceDB ANN · top-20"]
    HyDE --> Bm["BM25 retrieval<br/>top-20"]
    Dense --> RRF["hybrid.py: RRF fusion<br/>top-20 candidates"]
    Bm --> RRF
    RRF --> Rerank["reranker.py<br/>cross-encoder · top-8"]
    Rerank --> Expand["expander.py<br/>graph 1-hop · ≤12 chunks"]

    Expand -->|"no relevant chunks"| NF["error: not_found<br/>(LLM never called)"]
    Expand -->|"chunks found"| Prompt["prompt.py<br/>grounded system prompt"]
    Prompt --> LLM["LLM<br/>llm.complete()"]
    LLM --> Validate{"validator.py<br/>re-open files,<br/>check citations"}
    Validate -->|"invalid · retry ≤2"| Prompt
    Validate -->|"valid"| Scorer["scorer.py<br/>NLI grounding score"]
    Scorer --> SSE(["SSE stream → browser"])
    NF --> SSE
```

---

## Key Design Decisions

### Why src layout for the Python package?
The `src/` layout prevents the package from being accidentally importable from the project root
during testing. `pip install -e .` (or `uv sync`) installs the package properly, ensuring tests
run against the installed version, not the raw source tree.

### Why LanceDB over ChromaDB or Qdrant?
LanceDB is embedded (no server process), columnar (efficient for batch operations), and supports
hybrid search natively. ChromaDB is simpler but slower at scale. Qdrant requires a server.
For a local-first tool where a developer runs it on their laptop, embedded is the right choice.

### Why SSE over WebSockets?
SSE is unidirectional (server → client), which matches the answer streaming pattern perfectly.
It's simpler than WebSockets (no handshake, no keep-alive management), works through proxies and
firewalls without special configuration, and is natively supported by browsers via `EventSource`.

### Why HyDE for dense retrieval?
Natural language queries ("how does authentication work") produce embeddings in a different
semantic space than code embeddings. HyDE bridges this gap by generating a hypothetical code
snippet that would answer the query, then embedding that instead. The hypothetical snippet's
embedding is much closer to actual code in embedding space, dramatically improving recall.

### Why NLI for grounding scoring?
NLI (Natural Language Inference) models are trained to determine whether a "hypothesis" is
entailed by, contradicts, or is neutral to a "premise". By treating the answer sentence as the
hypothesis and the cited code chunk as the premise, we get a well-calibrated grounding signal
without any task-specific fine-tuning.
