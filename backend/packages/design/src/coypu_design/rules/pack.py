"""Rule packs (ADR 0021 §1): `load_pack` reads a `coypu/rules/1` definition, and `RulePack.limit` gives a
limit for a mode at a speed.

A pack's limits are values with units, written in the definition language. `common` holds the limits of every
band; each band holds those that apply up to its `v_max_kmh`, and overrides a common one of the same name. A
value may be an expression of the pack's other values: `limits["radius.min"]` names another limit (a band's
own, else a common one), and in a band `V` is the band's top speed. Each value is checked for its dimension
before it is computed, and refused with its line and column when it has the wrong one.

Two entries of a limit table are not values (T-203). `gauge.default` names one of the pack's `gauges`, the
structure gauge outline the gauge check uses; `gauge.widening` is an expression in `R`, a curve's radius, that
gives the outline's widening on that curve in metres. Each is checked when the pack loads: the name must be
one of the pack's outlines, and the expression must give a length for a radius.

A limit may change on a day (T-285): an entry of `dated` holds the limits that replace the common ones of the
same name from its `valid_from` on, and `RulePack.at(day)` gives the pack as it stands on a day. `load_pack`
gives the pack before any of them. A band's own value wins over a dated one, as it does over a common one.

A limit may depend on a track's category (T-285): `RulePack.in_category` gives the pack as a design of that
category reads it, where the category's limits replace every other one of the same name.

The loader is the definition language's (`coypu_params.load`), so its caps hold: 1 MiB, 25 000 lines, 25 000
nodes, no anchor, alias, tag or merge key. Every refusal is a `DefinitionError`,
`source:line:column: message`.
The pack's hash is the SHA-256 of its text, the key the project stores it under (ADR 0014 §4).
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_design.rules.schema import (
    EXTENSION_PREFIX,
    GAUGE_DEFAULT,
    GAUGE_NAME_PATTERN,
    GAUGE_NAMES,
    GAUGE_WIDENING,
    KIND,
    LIMITS,
    MAJOR,
    RADIUS_NAME,
    RATIO,
    VELOCITY,
    registry,
)
from coypu_design.sources import (
    KeyedDefinitionError,
    Source,
    key_position,
    read_sources,
    unknown_key,
    unknown_message,
)
from coypu_params.errors import DefinitionError, ExpressionError, UnitError
from coypu_params.expr import Expr, Lookup, Number, Unary, compile_expr
from coypu_params.loader import Definition, load, locate
from coypu_params.schema import LazySchema
from coypu_params.units import LENGTH, Dimension, Quantity, quantity, to_unit

LIMITS_TABLE: Final = "limits"
SPEED_NAME: Final = "V"
_REGISTRY: Final = LazySchema(registry)
_DESCRIBED: Final[Mapping[Dimension, str]] = {LENGTH: "a length", VELOCITY: "a speed, such as km/h"}
_GAUGE_NAME: Final = re.compile(GAUGE_NAME_PATTERN)
_PROBE_RADIUS_M: Final = 1000.0
BANDS_PREFIX: Final = "bands."
GAUGES_PREFIX: Final = "gauges."
DATED_PREFIX: Final = "dated."
CATEGORIES_PREFIX: Final = "categories."


def pack_hash(text: str) -> str:
    """The SHA-256 of a pack's text, as its UTF-8 bytes: the key it is stored under."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Widening:
    """`gauge.widening`: an expression in `R` (a radius) that gives a length, with the limits it may read and
    the band's top speed `V` when it is a band's."""

    text: str
    expr: Expr
    known: tuple[tuple[str, Quantity], ...] = ()
    speed: Quantity | None = None

    def at(self, radius_m: float) -> float:
        """The widening in metres on a curve of radius `radius_m` (its size); never below zero."""
        scope: dict[str, Any] = {LIMITS_TABLE: dict(self.known), RADIUS_NAME: quantity(abs(radius_m), "m")}
        if self.speed is not None:
            scope[SPEED_NAME] = self.speed
        value = to_unit(self.expr.evaluate(scope), "m")
        return max(0.0, value) if math.isfinite(value) else 0.0


@dataclass(frozen=True)
class Band:
    """The limits up to `v_max_kmh`: each in the unit `schema.LIMITS` names, and the user extensions as
    quantities. `gauge_default` and `widening` are the band's own `gauge.default` and `gauge.widening`."""

    v_max_kmh: float
    limits: Mapping[str, float] = field(default_factory=dict)
    extensions: Mapping[str, Quantity] = field(default_factory=dict)
    gauge_default: str | None = None
    widening: Widening | None = None


@dataclass(frozen=True)
class Dated:
    """Limits that replace the common ones of the same name from `valid_from` on (T-285)."""

    valid_from: datetime.date
    limits: Mapping[str, float] = field(default_factory=dict)
    extensions: Mapping[str, Quantity] = field(default_factory=dict)


@dataclass(frozen=True)
class Category:
    """The limits of one track category (T-285)."""

    name: str
    limits: Mapping[str, float] = field(default_factory=dict)
    extensions: Mapping[str, Quantity] = field(default_factory=dict)


@dataclass(frozen=True)
class RulePack:
    """A loaded and checked `coypu/rules/1`."""

    name: str
    modes: tuple[str, ...]
    common: Mapping[str, float]
    bands: tuple[Band, ...]
    gauges: Mapping[str, tuple[tuple[float, float], ...]]
    hash: str
    description: str = ""
    common_extensions: Mapping[str, Quantity] = field(default_factory=dict)
    source: str = ""
    gauge_default: str | None = None
    widening: Widening | None = None
    sources: Mapping[str, Source] = field(default_factory=dict)
    """Where its values come from (T-266, ADR 0030): `<limit>` for a common limit, `bands.<v_max_kmh>.<limit>`
    for a band's, `gauges.<name>` for an outline, `dated.<valid_from>.<limit>` for a dated one and
    `categories.<category>.<limit>` for a category's."""
    dated: tuple[Dated, ...] = ()
    categories: tuple[Category, ...] = ()
    replaced: Mapping[str, str] = field(default_factory=dict)
    """The limits a dated entry (`at`) or a category (`in_category`) replaces in this pack, by name: the
    `sources` key of the entry in force."""

    def in_category(self, name: str) -> RulePack:
        """The pack as a design of the category `name` reads it: that category's limits in place of the common
        and the bands' ones of the same name; the pack itself when it has none for the category."""
        found = next((item for item in self.categories if item.name == name), None)
        if found is None:
            return self
        own = {*found.limits, *found.extensions}
        bands = tuple(
            dataclasses.replace(
                band,
                limits={key: value for key, value in band.limits.items() if key not in own},
                extensions={key: value for key, value in band.extensions.items() if key not in own},
            )
            for band in self.bands
        )
        return dataclasses.replace(
            self,
            common={**self.common, **found.limits},
            common_extensions={**self.common_extensions, **found.extensions},
            bands=bands,
            replaced={**self.replaced, **{key: category_key(name, key) for key in own}},
        )

    def at(self, day: datetime.date) -> RulePack:
        """The pack as it stands on `day`: its common limits, with those of every dated entry in force by
        then in their place. The hash stays the text's."""
        common, extensions = dict(self.common), dict(self.common_extensions)
        replaced: dict[str, str] = {}
        for entry in self.dated:
            if entry.valid_from > day:
                break
            common.update(entry.limits)
            extensions.update(entry.extensions)
            for name in (*entry.limits, *entry.extensions):
                replaced[name] = dated_key(entry.valid_from, name)
        if not replaced:
            return self
        return dataclasses.replace(self, common=common, common_extensions=extensions, replaced=replaced)

    def band_for(self, speed_kmh: float | None) -> Band | None:
        """The band a speed falls in: the first whose `v_max_kmh` is at or above it. None for an unknown speed
        and for one above the highest band."""
        if speed_kmh is None or math.isnan(speed_kmh):
            return None
        for band in self.bands:
            if speed_kmh <= band.v_max_kmh:
                return band
        return None

    def limit(self, name: str, mode: str, speed_kmh: float | None) -> float | None:
        """The limit `name` for `mode` at `speed_kmh`, in its unit (`schema.LIMITS`): the band's own value,
        else the common one. None when the pack does not cover the mode or does not define the limit there."""
        if mode not in self.modes:
            return None
        band = self.band_for(speed_kmh)
        if band is not None and name in band.limits:
            return band.limits[name]
        return self.common.get(name)

    def extension(self, name: str, mode: str, speed_kmh: float | None) -> Quantity | None:
        """A user extension (`x_...`) for `mode` at `speed_kmh`, as a quantity; None when it is undefined."""
        if mode not in self.modes:
            return None
        band = self.band_for(speed_kmh)
        if band is not None and name in band.extensions:
            return band.extensions[name]
        return self.common_extensions.get(name)

    def gauge_name(self, mode: str, speed_kmh: float | None) -> str | None:
        """The name of the outline `gauge.default` names for `mode` at `speed_kmh`: the band's own, else the
        common one; None when the pack names none."""
        if mode not in self.modes:
            return None
        band = self.band_for(speed_kmh)
        if band is not None and band.gauge_default is not None:
            return band.gauge_default
        return self.gauge_default

    def gauge(self, mode: str, speed_kmh: float | None) -> tuple[tuple[float, float], ...] | None:
        """The structure gauge outline `(y, z)` for `mode` at `speed_kmh`; None when the pack names none."""
        name = self.gauge_name(mode, speed_kmh)
        return None if name is None else self.gauges.get(name)

    def widening_of(self, mode: str, speed_kmh: float | None) -> Widening | None:
        """`gauge.widening` for `mode` at `speed_kmh`: the band's own, else the common one; None without
        it."""
        if mode not in self.modes:
            return None
        band = self.band_for(speed_kmh)
        if band is not None and band.widening is not None:
            return band.widening
        return self.widening

    def limit_key(self, name: str, mode: str, speed_kmh: float | None) -> str:
        """The key of the entry `limit` reads for `name` (T-266): `bands.<v_max_kmh>.<name>` when the band's
        own value applies, the dated or the category's entry when one of them does, else `name`; empty when
        the pack does not cover the mode."""
        if mode not in self.modes:
            return ""
        band = self.band_for(speed_kmh)
        if band is not None and name in band.limits:
            return band_key(band.v_max_kmh, name)
        return self.replaced.get(name, name)

    def source_of(self, key: str) -> Source | None:
        """The source of the entry `key` (as `limit_key` gives it, or `gauges.<name>`); None without one."""
        return self.sources.get(key)

    def defines(self, name: str) -> bool:
        """Whether any band, or `common`, defines `name`."""
        return name in self.common or any(name in band.limits for band in self.bands)

    @property
    def top_speed_kmh(self) -> float | None:
        """The highest band's `v_max_kmh`; None for a pack without bands."""
        return self.bands[-1].v_max_kmh if self.bands else None


@dataclass(frozen=True)
class _Entry:
    name: str
    text: str
    path: tuple[str | int, ...]


def _lookups(root: Any) -> set[str]:
    """The limit names an expression reads through `limits["..."]`."""
    found: set[str] = set()
    stack = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, Lookup):
            if node.table == LIMITS_TABLE:
                found.add(node.key)
            continue
        for item in dataclasses.fields(node):
            value = getattr(node, item.name)
            children = value if isinstance(value, tuple) else (value,)
            stack.extend(child for child in children if dataclasses.is_dataclass(child))
    return found


def _bare_number(root: Any) -> bool:
    while isinstance(root, Unary):
        root = root.operand
    return isinstance(root, Number) and not root.unit


class _Reader:
    """Reads one definition's limit tables, each refusal at its line and column."""

    def __init__(self, definition: Definition) -> None:
        self.definition = definition

    def error(self, path: tuple[str | int, ...], message: str, *, at_key: bool = False) -> DefinitionError:
        line, column = locate(self.definition.document, path, at_key=at_key)
        return DefinitionError(self.definition.source, line, column, message)

    def table(
        self,
        entries: list[_Entry],
        known: Mapping[str, Quantity],
        speed: Quantity | None,
    ) -> tuple[dict[str, float], dict[str, Quantity], dict[str, Quantity]]:
        """The values of one table: the limits in their units, the extensions, and every value as a quantity
        (for the tables that read this one). `known` holds the quantities this table may read."""
        compiled: dict[str, tuple[_Entry, Expr]] = {}
        for entry in entries:
            if entry.name not in LIMITS and not entry.name.startswith(EXTENSION_PREFIX):
                raise self.error(
                    entry.path,
                    f"'{entry.name}' is not a limit this build knows; prefix a name of your own with "
                    f"'{EXTENSION_PREFIX}' to keep it as an extension",
                    at_key=True,
                )
            try:
                compiled[entry.name] = (entry, compile_expr(entry.text))
            except ExpressionError as error:
                raise self.error(entry.path, f"{entry.name}: {error.message}") from error
        values: dict[str, Quantity] = {}
        pending = {name: _lookups(expr.root) for name, (_entry, expr) in compiled.items()}
        while pending:
            ready = [name for name, needs in pending.items() if not needs & set(pending)]
            if not ready:
                name = sorted(pending)[0]
                raise self.error(compiled[name][0].path, f"{name}: the limits refer to each other in a cycle")
            for name in sorted(ready):
                entry, expr = compiled[name]
                values[name] = self._value(entry, expr, {**known, **values}, speed)
                del pending[name]
        limits: dict[str, float] = {}
        extensions: dict[str, Quantity] = {}
        for name, value in values.items():
            if name.startswith(EXTENSION_PREFIX):
                extensions[name] = value
                continue
            symbol = LIMITS[name][1]
            limits[name] = value.value if symbol == RATIO else to_unit(value, symbol)
        return limits, extensions, values

    def _value(self, entry: _Entry, expr: Expr, known: Mapping[str, Quantity], speed: Quantity | None):
        scope: dict[str, Any] = {LIMITS_TABLE: dict(known)}
        if speed is not None:
            scope[SPEED_NAME] = speed
        try:
            dimension = expr.check(scope)
            value = expr.evaluate(scope)
        except (ExpressionError, UnitError) as error:
            text = error.message if isinstance(error, ExpressionError) else str(error)
            raise self.error(entry.path, f"{entry.name}: {text}") from error
        if entry.name.startswith(EXTENSION_PREFIX):
            return value
        expected = LIMITS[entry.name][0]
        if dimension != expected:
            wanted = _DESCRIBED.get(expected, "a ratio, such as ‰, % or 1:n")
            raise self.error(
                entry.path,
                f"{entry.name} must be {wanted}, but '{entry.text}' has the dimension {dimension}",
            )
        if expected.is_dimensionless and _bare_number(expr.root):
            raise self.error(entry.path, f"{entry.name}: write the unit, such as ‰, % or 1:n")
        if value.value < 0.0:
            raise self.error(entry.path, f"{entry.name} must not be negative, but is {entry.text}")
        return value


def _entries(table: Mapping[str, str] | None, path: tuple[str | int, ...]) -> list[_Entry]:
    return [_Entry(name, text, (*path, name)) for name, text in (table or {}).items()]


def _split(entries: list[_Entry]) -> tuple[list[_Entry], dict[str, _Entry]]:
    """A table's value entries, and its `gauge.default` and `gauge.widening` entries by name."""
    values = [entry for entry in entries if entry.name not in GAUGE_NAMES]
    gauge = {entry.name: entry for entry in entries if entry.name in GAUGE_NAMES}
    return values, gauge


def _gauge_default(reader: _Reader, entry: _Entry | None, gauges: Mapping[str, object]) -> str | None:
    if entry is None:
        return None
    name = entry.text.strip()
    if not _GAUGE_NAME.fullmatch(name) or name not in gauges:
        known = ", ".join(sorted(gauges)) or "none"
        raise reader.error(
            entry.path, f"{GAUGE_DEFAULT} must name one of the pack's gauges ({known}), not '{entry.text}'"
        )
    return name


def _widening(
    reader: _Reader, entry: _Entry | None, known: Mapping[str, Quantity], speed: Quantity | None
) -> Widening | None:
    """`gauge.widening`, checked for its dimension with a radius in scope and computed once on a probe radius,
    so an expression that cannot be computed is refused when the pack loads."""
    if entry is None:
        return None
    try:
        expr = compile_expr(entry.text)
    except ExpressionError as error:
        raise reader.error(entry.path, f"{GAUGE_WIDENING}: {error.message}") from error
    widening = Widening(entry.text, expr, tuple(sorted(known.items())), speed)
    scope: dict[str, Any] = {LIMITS_TABLE: dict(known), RADIUS_NAME: quantity(_PROBE_RADIUS_M, "m")}
    if speed is not None:
        scope[SPEED_NAME] = speed
    try:
        dimension = expr.check(scope)
        if dimension != LENGTH:
            raise reader.error(
                entry.path,
                f"{GAUGE_WIDENING} must be a length computed from the radius R, but '{entry.text}' has the "
                f"dimension {dimension}",
            )
        widening.at(_PROBE_RADIUS_M)
    except (ExpressionError, UnitError) as error:
        text = error.message if isinstance(error, ExpressionError) else str(error)
        raise reader.error(entry.path, f"{GAUGE_WIDENING}: {text}") from error
    return widening


def band_key(v_max_kmh: float, name: str) -> str:
    """A band's limit as a `sources` key: `bands.<v_max_kmh>.<name>`, the speed as `:g` writes it."""
    return f"{BANDS_PREFIX}{v_max_kmh:g}.{name}"


def dated_key(valid_from: datetime.date, name: str) -> str:
    """A dated limit as a `sources` key: `dated.<valid_from>.<name>`, the day as the file writes it."""
    return f"{DATED_PREFIX}{valid_from.isoformat()}.{name}"


def category_key(category: str, name: str) -> str:
    """A category's limit as a `sources` key: `categories.<category>.<name>`."""
    return f"{CATEGORIES_PREFIX}{category}.{name}"


def _source_keys(data: Mapping[str, Any]) -> set[str]:
    """Every key a pack's `sources` may name: each common entry, each band's, each dated and each
    category's entry, and each outline."""
    keys = set((data.get("common") or {}).keys())
    for raw in data.get("bands", []):
        keys.update(band_key(float(raw["v_max_kmh"]), name) for name in raw["limits"])
    for raw in data.get("dated", []):
        keys.update(f"{DATED_PREFIX}{raw['valid_from']}.{name}" for name in raw["limits"])
    for category, limits in data.get("categories", {}).items():
        keys.update(category_key(category, name) for name in limits)
    keys.update(f"{GAUGES_PREFIX}{name}" for name in data.get("gauges", {}))
    return keys


def _sources(definition: Definition, data: Mapping[str, Any]) -> dict[str, Source]:
    raw = data.get("sources")
    keys = _source_keys(data)
    name = unknown_key(raw, keys.__contains__)
    if name is not None:
        line, column = key_position(definition.document, name)
        raise KeyedDefinitionError(definition.source, line, column, unknown_message(name))
    return read_sources(raw)


def _dated(reader: _Reader, data: Mapping[str, Any], known: Mapping[str, Quantity]) -> tuple[Dated, ...]:
    """The `dated` entries, each day a calendar date after the one before it. An entry's expressions read the
    common limits as they are without it."""
    found: list[Dated] = []
    for index, raw in enumerate(data.get("dated", [])):
        path = ("dated", index, "valid_from")
        try:
            day = datetime.date.fromisoformat(raw["valid_from"])
        except ValueError as error:
            raise reader.error(path, f"valid_from: '{raw['valid_from']}' is not a calendar date") from error
        if found and day <= found[-1].valid_from:
            raise reader.error(
                path,
                f"dated/{index}/valid_from must be after the entry before it ({found[-1].valid_from}): list "
                "the entries from the earliest",
            )
        limits, extensions, _values = reader.table(
            _entries(raw["limits"], ("dated", index, "limits")), known, None
        )
        found.append(Dated(day, limits, extensions))
    return tuple(found)


def _categories(
    reader: _Reader, data: Mapping[str, Any], known: Mapping[str, Quantity]
) -> tuple[Category, ...]:
    """The `categories` tables; their expressions read the common limits."""
    found: list[Category] = []
    for name, raw in data.get("categories", {}).items():
        limits, extensions, _values = reader.table(_entries(raw, ("categories", name)), known, None)
        found.append(Category(name, limits, extensions))
    return tuple(found)


def pack_of(definition: Definition, text: str) -> RulePack:
    """Check a loaded definition against `coypu/rules/1`, its limits against their names and units, and its
    bands against their order."""
    data = _REGISTRY.validate(definition)
    sources = _sources(definition, data)
    reader = _Reader(definition)
    gauges = {
        name: tuple((float(y), float(z)) for y, z in points)
        for name, points in data.get("gauges", {}).items()
    }
    common_entries, common_gauge = _split(_entries(data.get("common"), ("common",)))
    common, common_extensions, common_values = reader.table(common_entries, {}, None)
    common_default = _gauge_default(reader, common_gauge.get(GAUGE_DEFAULT), gauges)
    common_widening = _widening(reader, common_gauge.get(GAUGE_WIDENING), common_values, None)
    bands: list[Band] = []
    for index, raw in enumerate(data.get("bands", [])):
        v_max = float(raw["v_max_kmh"])
        if bands and not v_max > bands[-1].v_max_kmh:
            raise reader.error(
                ("bands", index, "v_max_kmh"),
                f"bands/{index}/v_max_kmh must be above the band before it ({bands[-1].v_max_kmh:g} km/h): "
                "list the bands from the slowest",
            )
        band_entries, band_gauge = _split(_entries(raw["limits"], ("bands", index, "limits")))
        speed = quantity(v_max, "km/h")
        limits, extensions, values = reader.table(band_entries, common_values, speed)
        bands.append(
            Band(
                v_max,
                limits,
                extensions,
                _gauge_default(reader, band_gauge.get(GAUGE_DEFAULT), gauges),
                _widening(reader, band_gauge.get(GAUGE_WIDENING), {**common_values, **values}, speed),
            )
        )
    return RulePack(
        name=data["name"],
        modes=tuple(data["modes"]),
        common=common,
        bands=tuple(bands),
        gauges=gauges,
        hash=pack_hash(text),
        description=data.get("description", ""),
        common_extensions=common_extensions,
        source=definition.source,
        gauge_default=common_default,
        widening=common_widening,
        sources=sources,
        dated=_dated(reader, data, common_values),
        categories=_categories(reader, data, common_values),
    )


def load_pack(text: str, *, source: str = "rules") -> RulePack:
    """Read a rule pack from `text`. Every refusal is a `DefinitionError`, `source:line:column: message`: the
    language's caps and banned constructs, the schema, an unknown limit name, a value of the wrong unit, and
    speed bands out of order."""
    definition = load(text, source=source)
    if definition.schema.kind != KIND:
        line, column = locate(definition.document, ("schema",))
        raise DefinitionError(
            source,
            line,
            column,
            f"a rule pack declares schema: coypu/{KIND}/{MAJOR}, not {definition.schema}",
        )
    return pack_of(definition, text)
