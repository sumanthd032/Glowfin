"""Whether a repository's index can serve questions as it is.

Kept apart from the engine so ``glowfin list``, ``status`` and ``doctor`` can answer without
loading the search and answer machinery.
"""

from __future__ import annotations

import shlex
from typing import TYPE_CHECKING

from glowfin.models import embedder_fingerprint
from glowfin.storage.metadata import INDEX_FORMAT_VERSION, OLDEST_SERVED_FORMAT

if TYPE_CHECKING:
    from glowfin.config import Config
    from glowfin.storage.metadata import RepoRecord


def _model_label(model_fingerprint: str) -> str:
    name, _, rest = model_fingerprint.partition("@")
    return f"{name} (8-bit)" if "quant" in rest or "int8" in rest else name


def index_problem(config: Config, repo: RepoRecord) -> str | None:
    """Why ``repo``'s index can't serve questions as it is, or ``None`` when it is current."""
    command = f"glowfin index {shlex.quote(repo.source)}"
    rebuild = f"Rebuild it with: {command}"
    if repo.index_version > INDEX_FORMAT_VERSION:
        return (
            f"{repo.name} was indexed by a newer Glowfin release. Upgrade Glowfin, or rebuild "
            f"it with: {command}"
        )
    if repo.index_version < OLDEST_SERVED_FORMAT and repo.status == "ready":
        return (
            f"{repo.name} was indexed by an older Glowfin release, before search was upgraded. "
            f"{rebuild}"
        )
    built_with = repo.embedder
    current = embedder_fingerprint(config.index.embedding_model)
    if built_with and built_with != current:
        problem = (
            f"{repo.name} was indexed with a different embedding model "
            f"({_model_label(built_with)}, now {_model_label(current)}), so its vectors can't be "
            "compared with new questions. "
        )
        keep = _setting_for(built_with)
        if keep is None:
            return problem + rebuild
        return problem + (
            f'To keep using it, set embedding_model = "{keep}" under [index] in .glowfin.toml. '
            f"To move to the new model, rebuild it with: {command}"
        )
    return None


def _setting_for(model_fingerprint: str) -> str | None:
    """The ``embedding_model`` value that selects exactly these weights again, if there is one."""
    # A fingerprint is "<setting>@<revision>#<file>", and the setting may hold an "@" of its own.
    setting = model_fingerprint.rpartition("@")[0]
    return setting if setting and embedder_fingerprint(setting) == model_fingerprint else None
