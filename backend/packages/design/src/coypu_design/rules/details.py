"""A rule pack's entries with their sources (T-266, ADR 0030), as the Pack details dialog lists them.

`entries` reads the pack's text again for each value as it is written ("150 mm", "1:1.25") and pairs it with
the loaded value, its unit and the entry's source. The common entries come first, in the file's order, then
each band's, then each category's and the dated ones (T-285); `gauges` lists the outlines by name.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from coypu_design.rules.pack import (
    GAUGES_PREFIX,
    Band,
    Category,
    Dated,
    RulePack,
    band_key,
    category_key,
    dated_key,
)
from coypu_design.rules.schema import LIMITS
from coypu_design.sections.edit import unit_of
from coypu_design.sources import Source
from coypu_params import load


@dataclass(frozen=True)
class Entry:
    """One limit of a pack: its `sources` key, its name, its value as written and as loaded, in `unit`
    (None for `gauge.default` and `gauge.widening`), the band's top speed (None for a common one), its
    source, the day a dated one applies from and the track category of a category's one (each empty for any
    other)."""

    key: str
    name: str
    text: str
    value: float | None
    unit: str
    v_max_kmh: float | None
    source: Source | None
    valid_from: str = ""
    category: str = ""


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


def _table(pack: RulePack, raw: Mapping[str, Any], part: Band | Category | Dated | None) -> list[Entry]:
    values = pack.common if part is None else part.limits
    extensions = pack.common_extensions if part is None else part.extensions
    band = part if isinstance(part, Band) else None
    dated = part if isinstance(part, Dated) else None
    category = part if isinstance(part, Category) else None
    out: list[Entry] = []
    for name, text in raw.items():
        key = str(name)
        if band is not None:
            key = band_key(band.v_max_kmh, key)
        elif dated is not None:
            key = dated_key(dated.valid_from, key)
        elif category is not None:
            key = category_key(category.name, key)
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
                valid_from="" if dated is None else dated.valid_from.isoformat(),
                category="" if category is None else category.name,
            )
        )
    return out


def entries(pack: RulePack, text: str) -> tuple[Entry, ...]:
    """The pack's limits with their sources: the common ones, then each band's, then each
    category's and each dated entry's, each in the file's order."""
    data = load(text, source=pack.source or pack.name).data
    out = _table(pack, data.get("common") or {}, None)
    for raw, band in zip(data.get("bands") or [], pack.bands, strict=False):
        out.extend(_table(pack, raw.get("limits") or {}, band))
    for item in pack.categories:
        out.extend(_table(pack, (data.get("categories") or {}).get(item.name) or {}, item))
    for raw, entry in zip(data.get("dated") or [], pack.dated, strict=False):
        out.extend(_table(pack, raw.get("limits") or {}, entry))
    return tuple(out)


def gauges(pack: RulePack) -> tuple[GaugeEntry, ...]:
    """The pack's outlines by name, each with its point count and source; `default` when the common
    `gauge.default` names it."""
    return tuple(
        GaugeEntry(name, len(points), name == pack.gauge_default, pack.source_of(f"{GAUGES_PREFIX}{name}"))
        for name, points in sorted(pack.gauges.items())
    )
