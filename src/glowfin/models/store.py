"""Finding and downloading model files, cache first.

Files live in the standard Hugging Face cache (``HF_HOME``, by default ``~/.cache/huggingface``),
so they are shared with other tools and can be managed with the usual commands. Loading only
ever reads that cache; the network is used solely to fetch files that are missing, once, either
on first use or through ``glowfin models pull``.
"""

from __future__ import annotations

from pathlib import Path

from glowfin.models.registry import OPTIONAL_FILES, ModelSpec


class ModelNotAvailableError(RuntimeError):
    """A model's files are not in the local cache and could not be downloaded."""


def cached_files(spec: ModelSpec) -> dict[str, Path]:
    """Return the model files already in the local cache, without touching the network."""
    from huggingface_hub import try_to_load_from_cache

    found: dict[str, Path] = {}
    for filename in (*spec.required_files, *OPTIONAL_FILES):
        hit = try_to_load_from_cache(spec.repo_id, filename, revision=spec.revision)
        if isinstance(hit, str):
            found[filename] = Path(hit)
    return found


def is_cached(spec: ModelSpec) -> bool:
    """``True`` when every file needed to run the model is cached locally."""
    found = cached_files(spec)
    return all(name in found for name in spec.required_files)


def download(spec: ModelSpec) -> None:
    """Fetch the model's files into the cache (a no-op for files already there)."""
    from huggingface_hub import snapshot_download

    try:
        snapshot_download(
            spec.repo_id,
            revision=spec.revision,
            allow_patterns=[*spec.required_files, *OPTIONAL_FILES],
        )
    except Exception as exc:  # noqa: BLE001 - network, proxy, auth and HTTP errors alike
        raise ModelNotAvailableError(
            f"Couldn't download the model {spec.name} ({type(exc).__name__}: {exc}). "
            "Check your internet connection, then run `glowfin models pull`."
        ) from exc


def locate(spec: ModelSpec, *, allow_download: bool = True) -> dict[str, Path]:
    """Return local paths of the model's files, downloading missing ones if allowed.

    Raises:
        ModelNotAvailableError: The files are missing and downloading is not allowed or fails.
    """
    found = cached_files(spec)
    if all(name in found for name in spec.required_files):
        return found
    if not allow_download:
        raise ModelNotAvailableError(
            f"The model {spec.name} isn't downloaded yet. Run `glowfin models pull` once while "
            "online; after that Glowfin runs without network access."
        )
    download(spec)
    found = cached_files(spec)
    missing = [name for name in spec.required_files if name not in found]
    if missing:
        raise ModelNotAvailableError(
            f"{spec.repo_id} at revision {spec.revision} has no {', '.join(missing)}. Glowfin "
            "needs an ONNX export (onnx/model.onnx) and a tokenizer.json in the repository."
        )
    return found
