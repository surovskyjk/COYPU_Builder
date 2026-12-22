"""A rule pack's entries with their sources (T-266, ADR 0030), as the Pack details dialog lists them.

`entries` reads the pack's text again for each value as it is written ("150 mm", "1:1.25") and pairs it with
the loaded value, its unit and the entry's source. The common entries come first, in the file's order, then
each band's; `gauges` lists the outlines by name.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from coypu_design.rules.pack import GAUGES_PREFIX, Band, RulePack, band_key
from coypu_design.rules.schema import LIMITS
from coypu_design.sections.edit import unit_of
from coypu_design.sources import Source
from coypu_params import load


@dataclass(frozen=True)
class Entry:
    """One limit of a pack: its `sources` key, its name, its value as written and as loaded, in `unit`
    (None for `gauge.default` and `gauge.widening`), the band's top speed (None for a common one) and its
    source."""

    key: str
    name: str
    text: str
    value: float | None
    unit: str
    v_max_kmh: float | None
    source: Source | None


@dataclass(frozen=True)
class GaugeEntry:
    name: str
    points: int
    default: bool
    source: Source | None


def _value(name: str, values: Mapping[str, float], extensions: Mapping[str, Any]) -> tuple[float | None, str]:
    if name in values:
        return float(values[name]), LIMITS[name][1]
    if name in extensions:
        quantity = extensions[name]
        return float(quantity.value), unit_of(quantity.dimension)
    return None, ""


def _table(pack: RulePack, raw: Mapping[str, Any], band: Band | None) -> list[Entry]:
    values = pack.common if band is None else band.limits
    extensions = pack.common_extensions if band is None else band.extensions
    out: list[Entry] = []
    for name, text in raw.items():
        key = str(name) if band is None else band_key(band.v_max_kmh, str(name))
        value, unit = _value(str(name), values, extensions)
        out.append(
            Entry(
                key=key,
                name=str(name),
                text=str(text),
                value=value,
                unit=unit,
                v_max_kmh=None if band is None else band.v_max_kmh,
                source=pack.source_of(key),
            )
        )
    return out


def entries(pack: RulePack, text: str) -> tuple[Entry, ...]:
    """The pack's limits with their sources: the common ones, then each band's, each in the file's order."""
    data = load(text, source=pack.source or pack.name).data
    out = _table(pack, data.get("common") or {}, None)
    for raw, band in zip(data.get("bands") or [], pack.bands, strict=False):
        out.extend(_table(pack, raw.get("limits") or {}, band))
    return tuple(out)


def gauges(pack: RulePack) -> tuple[GaugeEntry, ...]:
    """The pack's outlines by name, each with its point count and source; `default` when the common
    `gauge.default` names it."""
    return tuple(
        GaugeEntry(name, len(points), name == pack.gauge_default, pack.source_of(f"{GAUGES_PREFIX}{name}"))
        for name, points in sorted(pack.gauges.items())
    )
