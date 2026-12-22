"""Built-in context-data providers: ČÚZK DMR 5G and DMR 4G (T-133), ČÚZK DMP 1G (T-151), the Copernicus DEM
GLO-30 (T-133), ČÚZK ZABAGED vegetation and water (T-154), ČÚZK buildings with floors (T-154 B) and
OpenStreetMap through Overpass (T-154 C).

A provider sits behind the same seam as a file reader (`coypu_io_gis/sources/registry.py: SourceProvider`):
`inspect`
answers from the service's index or, for a WFS, from the request plan; `fetch` downloads into the provider
cache (`cache.py`), and the files then go through the ordinary readers. `register_builtin_providers()` puts
the seven on the provider registry; it is idempotent and the server calls it at start-up. Importing this
package imports none of the network or GIS libraries: each provider module imports its own when it is first
used.

The helpers here read a provider `query`, the JSON object a client sends with `provider`: a `clip` in the
wire form of `ImportSettings.clip` and provider-specific limits.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from typing import Any

from coypu_io_gis.sources import registry
from coypu_model.sources import BBoxClip, ClipRegion, CorridorClip


def canonical_query(query: Mapping[str, Any]) -> str:
    """The request as canonical JSON (sorted keys, no spaces): what `ProviderOrigin.query` records."""
    return json.dumps(query, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _number(source: Mapping[str, Any], name: str, *, required: bool = True) -> float | None:
    value = source.get(name)
    if value is None:
        if required:
            raise ValueError(f"clip.{name} is required")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"clip.{name} must be a finite number, got {value!r}")
    return float(value)


def clip_from_query(query: Mapping[str, Any], default_buffer_m: float) -> ClipRegion:
    """The query's `clip` as a domain clip; absent, a corridor of `default_buffer_m` around every alignment.
    The wire shape is the one of `ImportSettings.clip`: `{"type": "corridor", "buffer_m": ...,
    "alignment_ids": [...], "station_from": ..., "station_to": ...}` or `{"type": "bbox", "min_e": ...}`.
    Raises `ValueError` for anything else."""
    raw = query.get("clip")
    if raw is None:
        return CorridorClip(default_buffer_m)
    if not isinstance(raw, Mapping):
        raise ValueError("clip must be an object with a 'type' of 'corridor' or 'bbox'")
    kind = raw.get("type")
    if kind == "corridor":
        ids = raw.get("alignment_ids")
        ids = () if ids is None else ids
        if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
            raise ValueError("clip.alignment_ids must be a list of strings")
        buffer_m = _number(raw, "buffer_m", required=False)
        return CorridorClip(
            default_buffer_m if buffer_m is None else buffer_m,
            tuple(ids),
            _number(raw, "station_from", required=False),
            _number(raw, "station_to", required=False),
        )
    if kind == "bbox":
        return BBoxClip(*(float(_number(raw, n)) for n in ("min_e", "min_n", "max_e", "max_n")))  # type: ignore[arg-type]
    raise ValueError(f"clip.type must be 'corridor' or 'bbox', got {kind!r}")


def clip_to_query(clip: ClipRegion) -> dict[str, Any]:
    if isinstance(clip, BBoxClip):
        return {
            "type": "bbox",
            "min_e": clip.min_e,
            "min_n": clip.min_n,
            "max_e": clip.max_e,
            "max_n": clip.max_n,
        }
    out: dict[str, Any] = {"type": "corridor", "buffer_m": clip.buffer_m}
    if clip.alignment_ids:
        out["alignment_ids"] = list(clip.alignment_ids)
    if clip.station_from is not None:
        out["station_from"] = clip.station_from
    if clip.station_to is not None:
        out["station_to"] = clip.station_to
    return out


def clip_in_crs(polygon: Any, project_crs: Any, horizontal_crs: str) -> Any:
    """The clip polygon in `horizontal_crs`, the CRS a WFS answers in; the polygon itself when the project is
    in that CRS already. `project_crs` is the project's `ProjectCRS`. shapely, numpy and pyproj load here,
    not when this package is imported."""
    import numpy as np
    import shapely

    from coypu_kernel.crs import ProjectCRS

    target = ProjectCRS(horizontal_crs)
    if project_crs == target:
        return polygon

    def convert(coords: np.ndarray) -> np.ndarray:
        e, n = target.from_crs(project_crs.crs, coords[:, 0], coords[:, 1])
        return np.column_stack([e, n])

    return shapely.transform(polygon, convert)


def is_snapshot(provider: Any) -> bool:
    """True for a snapshot provider: its source embeds the fetched bytes and an open never fetches (T-156 A2).
    A provider without the `snapshot` attribute is not one."""
    return bool(getattr(provider, "snapshot", False))


def provider_known(provider_id: str) -> bool:
    """Whether a registered provider has this id: a newer build may write one that is not."""
    return any(provider.provider_id == provider_id for provider in registry.providers())


def provider_reader(provider_id: str) -> str | None:
    """The reader format a registered provider declares for its bodies (its `format_id`), or None when no
    registered provider has the id. A snapshot is read with this reader, never with the format the file names
    (T-156 A2, fix round 2)."""
    for provider in registry.providers():
        if provider.provider_id == provider_id:
            return getattr(provider, "format_id", None)
    return None


def check_keys(query: Mapping[str, Any], allowed: tuple[str, ...]) -> None:
    unknown = sorted(set(query) - set(allowed))
    if unknown:
        raise ValueError(
            f"unknown query field(s) {', '.join(unknown)}; this provider takes {', '.join(allowed)}"
        )


def max_total_mb(query: Mapping[str, Any], default: float) -> float:
    value = query.get("max_total_mb", default)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not (math.isfinite(value) and value > 0)
    ):
        raise ValueError(f"max_total_mb must be a number > 0, got {value!r}")
    return float(value)


def register_builtin_providers() -> None:
    """Register the built-in providers that are not registered yet."""
    from coypu_io_gis.providers.copernicus import CopernicusGlo30Provider
    from coypu_io_gis.providers.cuzk_buildings import cuzk_buildings_provider
    from coypu_io_gis.providers.cuzk_parcels import cuzk_parcels_provider
    from coypu_io_gis.providers.cuzk_terrain import (
        cuzk_dmp1g_provider,
        cuzk_dmr4g_provider,
        cuzk_dmr5g_provider,
    )
    from coypu_io_gis.providers.cuzk_zabaged import cuzk_zabaged_provider
    from coypu_io_gis.providers.osm_overpass import osm_overpass_provider

    known = {p.provider_id for p in registry.providers()}
    for provider in (
        cuzk_dmr5g_provider(),
        cuzk_dmr4g_provider(),
        cuzk_dmp1g_provider(),
        CopernicusGlo30Provider(),
        cuzk_zabaged_provider(),
        cuzk_buildings_provider(),
        osm_overpass_provider(),
        cuzk_parcels_provider(),  # T-259
    ):
        if provider.provider_id not in known:
            registry.register_provider(provider)
