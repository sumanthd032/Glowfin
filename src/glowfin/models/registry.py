"""The local models Glowfin runs, pinned to exact Hugging Face revisions.

Every default model is an official ONNX export published in the model's own repository, so
inference needs only ``onnxruntime`` and ``tokenizers``: no PyTorch, and no
``trust_remote_code``. Revisions are pinned commits, which keeps the vectors behind an index
reproducible and lets loading skip the network entirely once the files are cached.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ModelKind = Literal["embedder", "cross-encoder"]

# Fetched alongside the required files when present; tokenizer settings live in them.
OPTIONAL_FILES: tuple[str, ...] = (
    "tokenizer_config.json",
    "special_tokens_map.json",
    "config.json",
)


@dataclass(frozen=True)
class ModelSpec:
    """Where a model's files come from and how Glowfin runs it.

    Attributes:
        name: The id used in configuration and logs.
        repo_id: Hugging Face repository holding the files.
        revision: Pinned commit of that repository (or a branch for custom models).
        kind: ``embedder`` (mean-pooled sentence vectors) or ``cross-encoder`` (pair scores).
        role: What Glowfin uses the model for, shown by ``glowfin models list``.
        onnx_file: Path of the ONNX graph inside the repository.
        max_length: Token cap per input (per pair for cross-encoders).
        labels: Output labels of a multi-class cross-encoder, in column order.
    """

    name: str
    repo_id: str
    revision: str
    kind: ModelKind
    role: str
    onnx_file: str = "onnx/model.onnx"
    max_length: int = 512
    labels: tuple[str, ...] = ()

    @property
    def required_files(self) -> tuple[str, ...]:
        return (self.onnx_file, "tokenizer.json")


EMBEDDER = ModelSpec(
    name="jinaai/jina-embeddings-v2-base-code",
    repo_id="jinaai/jina-embeddings-v2-base-code",
    revision="516f4baf13dec4ddddda8631e019b5737c8bc250",
    kind="embedder",
    role="embeds code for semantic search",
    # The model accepts 8192 tokens, but its attention memory grows with the square of the
    # length. 1024 leaves headroom above the 512-token chunk budget without risking RAM.
    max_length=1024,
    # fp32 export: identical vectors to the PyTorch model (so pre-ONNX indexes stay valid).
    # The 8-bit export is 1.8x faster but found 16/20 instead of 18/20 eval targets.
)

RERANKER = ModelSpec(
    name="cross-encoder/ms-marco-MiniLM-L-6-v2",
    # The repository was renamed upstream; the old id still redirects, the new one is direct.
    repo_id="cross-encoder/ms-marco-MiniLM-L6-v2",
    revision="233902d25c440f23af6f7d6e94d2946bac0bee0a",
    kind="cross-encoder",
    role="reranks search results",
    # O2 = transformer-fused graph: same scores as the plain export, about 1.5x faster on CPU.
    onnx_file="onnx/model_O2.onnx",
)

NLI = ModelSpec(
    name="cross-encoder/nli-deberta-v3-small",
    repo_id="cross-encoder/nli-deberta-v3-small",
    revision="fa2804872c3b4bd748f38c0185cc85775361e735",
    kind="cross-encoder",
    role="checks answers and doc claims against the code",
    labels=("contradiction", "entailment", "neutral"),
    # O2 matches the plain export exactly; the 8-bit export disagreed on 1 in 4 labels.
    onnx_file="onnx/model_O2.onnx",
)

DEFAULT_MODELS: tuple[ModelSpec, ...] = (EMBEDDER, RERANKER, NLI)
_KNOWN = {spec.name: spec for spec in DEFAULT_MODELS}


def resolve(name: str, kind: ModelKind) -> ModelSpec:
    """Return the spec for ``name``.

    Unknown names are treated as Hugging Face repositories that publish ``onnx/model.onnx``
    and ``tokenizer.json``. Append ``@<commit>`` to pin one (``org/model@abc123``); without a
    pin the latest revision on ``main`` is used.
    """
    known = _KNOWN.get(name)
    if known is not None:
        return known
    repo_id, _, revision = name.partition("@")
    return ModelSpec(
        name=name,
        repo_id=repo_id,
        revision=revision or "main",
        kind=kind,
        role="custom model",
    )


def fingerprint(spec: ModelSpec) -> str:
    """Identity of the exact weights behind an index: name, revision and ONNX file.

    Vectors from different fingerprints are not comparable, so an index records the
    fingerprint of the embedder that built it.
    """
    return f"{spec.name}@{spec.revision}#{spec.onnx_file}"
