"""ONNX Runtime inference for the embedder and cross-encoders.

These classes replace sentence-transformers' ``SentenceTransformer`` and ``CrossEncoder`` with
the same call shapes (``encode`` and ``predict``), so callers and their test doubles are
unchanged. Tokenization uses the model's own ``tokenizer.json`` through the ``tokenizers``
library; nothing here imports PyTorch.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

import numpy as np

if TYPE_CHECKING:
    from tokenizers import Encoding, Tokenizer


class _Session(Protocol):
    """The slice of ``onnxruntime.InferenceSession`` used here (fakeable in tests)."""

    def get_inputs(self) -> Sequence[Any]: ...

    def get_outputs(self) -> Sequence[Any]: ...

    def run(self, output_names: list[str] | None, input_feed: dict[str, Any]) -> list[Any]: ...


# Batching: on a CPU, one input per run beats batching: a batch pads every input to its longest,
# and 8-bit models quantize activations over the whole batch, so a text's score or vector would
# depend on what it was batched with. Measured on Prometheus code: ms-marco reranking of 20
# candidates 1.03 s -> 0.54 s, the 8-bit gte reranker on 10 3.9 s -> 2.1 s (in batches its top
# pick changed with the company in 3 of 8 queries), NLI on 24 pairs 8.8 s -> 3.8 s, and embedding
# ~1.4x faster with vectors closer to the full-precision model.


def create_session(model_path: Path, threads: int | None = None) -> _Session:
    """Open an ONNX model on the CPU with full graph optimisations and quiet logging."""
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.log_severity_level = 3  # errors only; ORT's warnings are not actionable for users
    if threads:
        options.intra_op_num_threads = threads
    session: _Session = ort.InferenceSession(
        str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
    )
    return session


def load_tokenizer(files: dict[str, Path], max_length: int) -> Tokenizer:
    """Load ``tokenizer.json`` with truncation at ``max_length`` and padding to the batch."""
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(files["tokenizer.json"]))
    pad_token = _pad_token(files)
    pad_id = tokenizer.token_to_id(pad_token)
    tokenizer.enable_truncation(max_length=max_length)
    tokenizer.enable_padding(pad_id=pad_id if pad_id is not None else 0, pad_token=pad_token)
    return tokenizer


def _pad_token(files: dict[str, Path]) -> str:
    """Read the padding token from the tokenizer config files, defaulting to ``[PAD]``."""
    for name in ("tokenizer_config.json", "special_tokens_map.json"):
        path = files.get(name)
        if path is None:
            continue
        value = json.loads(path.read_text(encoding="utf-8")).get("pad_token")
        if isinstance(value, dict):
            value = value.get("content")
        if isinstance(value, str) and value:
            return value
    return "[PAD]"


class _OnnxModel:
    """Shared plumbing: tokenize, build the feed the graph expects, run it."""

    def __init__(self, session: _Session, tokenizer: Tokenizer) -> None:
        self.session = session
        self.tokenizer = tokenizer
        self._input_names = {i.name for i in session.get_inputs()}

    def _run(self, encodings: list[Encoding]) -> tuple[np.ndarray, np.ndarray]:
        """Return the graph's first output and the attention mask used."""
        ids = np.asarray([e.ids for e in encodings], dtype=np.int64)
        mask = np.asarray([e.attention_mask for e in encodings], dtype=np.int64)
        feed: dict[str, np.ndarray] = {"input_ids": ids, "attention_mask": mask}
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.asarray([e.type_ids for e in encodings], dtype=np.int64)
        output = self.session.run(None, feed)[0]
        return np.asarray(output, dtype=np.float32), mask


class OnnxEmbedder(_OnnxModel):
    """Pooled, L2-normalised sentence embeddings (``SentenceTransformer.encode``).

    ``pooling`` is ``mean`` (average of the token vectors, masking padding) or ``cls`` (the first
    token's vector), whichever the model was trained with.
    """

    def __init__(
        self,
        session: _Session,
        tokenizer: Tokenizer,
        dimension: int,
        pooling: str = "mean",
        query_prefix: str = "",
    ) -> None:
        super().__init__(session, tokenizer)
        # The graph says how wide its vectors are; ``dimension`` is only the fallback.
        outputs = session.get_outputs() if hasattr(session, "get_outputs") else []
        shape = getattr(outputs[0], "shape", None) if outputs else None
        width = shape[-1] if shape else None
        self.dimension = width if isinstance(width, int) and width > 0 else dimension
        self.pooling = pooling
        self.query_prefix = query_prefix  # what the model wants before a search query

    def encode(
        self,
        sentences: list[str],
        *,
        batch_size: int = 1,
        normalize_embeddings: bool = True,
    ) -> np.ndarray:
        """Embed ``sentences`` into a ``(len(sentences), dimension)`` float32 array.

        One input per run by default (see the note on batching above). With larger batches, inputs are
        processed longest first so each batch pads to similar lengths, then returned in the
        caller's order.
        """
        if not sentences:
            return np.empty((0, self.dimension), dtype=np.float32)
        order = sorted(range(len(sentences)), key=lambda i: -len(sentences[i]))
        result: np.ndarray | None = None
        for start in range(0, len(order), batch_size):
            batch = order[start : start + batch_size]
            hidden, mask = self._run(self.tokenizer.encode_batch([sentences[i] for i in batch]))
            if self.pooling == "cls":
                pooled = hidden[:, 0, :]
            else:
                weights = mask[:, :, None].astype(np.float32)
                pooled = (hidden * weights).sum(axis=1) / np.clip(weights.sum(axis=1), 1e-9, None)
            if normalize_embeddings:
                norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                pooled = pooled / np.clip(norms, 1e-12, None)
            if result is None:
                self.dimension = pooled.shape[1]
                result = np.empty((len(sentences), self.dimension), dtype=np.float32)
            result[batch] = pooled
        assert result is not None
        return result


class OnnxCrossEncoder(_OnnxModel):
    """Scores text pairs (``CrossEncoder.predict``).

    Single-output models (rerankers) return raw logits; multi-label models (NLI) return
    logits, or probabilities with ``apply_softmax=True``.
    """

    def predict(
        self,
        sentences: list[list[str]] | list[tuple[str, str]],
        *,
        batch_size: int = 1,
        apply_softmax: bool = False,
    ) -> np.ndarray:
        """Score each pair; one pair per run by default (see the note on batching above)."""
        if not sentences:
            return np.empty((0,), dtype=np.float32)
        pairs = [(str(a), str(b)) for a, b in sentences]
        # Longest first, so each batch pads to similar lengths; results go back in input order.
        order = sorted(range(len(pairs)), key=lambda i: -len(pairs[i][0]) - len(pairs[i][1]))
        rows: list[np.ndarray] = [np.empty(0)] * len(pairs)
        for start in range(0, len(order), batch_size):
            batch = order[start : start + batch_size]
            logits, _mask = self._run(self.tokenizer.encode_batch([pairs[i] for i in batch]))
            for row, i in zip(logits, batch, strict=True):
                rows[i] = row
        logits = np.vstack(rows)
        if logits.shape[1] == 1:
            flat: np.ndarray = logits[:, 0]
            return flat
        if apply_softmax:
            shifted = np.exp(logits - logits.max(axis=1, keepdims=True))
            probs: np.ndarray = shifted / shifted.sum(axis=1, keepdims=True)
            return probs
        return logits
