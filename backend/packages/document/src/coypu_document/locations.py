"""Where the provider caches live, and which provider ids name a cache folder (T-164 D-b).

The project file names a provider's cache folder, so the file needs these locations without importing the
provider registry. The folder is the backend's per-user cache folder (coypu_protocol.paths, T-160), so a
COYPU_BUILDER_HOME override reaches the provider caches too."""

from __future__ import annotations

from pathlib import Path

from coypu_protocol import paths


def providers_cache_root() -> Path:
    """The folder that holds one sub-folder per provider."""
    return paths.cache_dir() / "providers"


def provider_cache_dir(provider_id: str) -> Path:
    if not provider_id or any(ch in provider_id for ch in '/\\:*?"<>| ') or provider_id.startswith("."):
        raise ValueError(f"'{provider_id}' is not a usable provider id for a cache folder")
    return providers_cache_root() / provider_id
