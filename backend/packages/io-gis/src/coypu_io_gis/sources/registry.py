"""Readers, providers and plugin discovery for context-data sources (ADR 0009, ADR 0010 decision 4).

Built-in readers register directly. Third-party readers and providers are Python entry points in the groups
`coypu_builder.readers` and `coypu_builder.providers`; an entry point is imported only when its name is in the
user's allow-list, so a discovered plugin that is not listed never runs any of its code. Plugins are trusted
code, but a plugin that fails to load is recorded and never stops the backend.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from coypu_document.readers import READER_NAME_MAX, reader_name_usable
from coypu_io_gis.config import UserConfig, load_user_config
from coypu_io_gis.message_keys import MESSAGES
from coypu_io_landxml.dialects import resolve_coordinates
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.messages import keyed
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol.messages import MessageRef

READER_GROUP = "coypu_builder.readers"
PROVIDER_GROUP = "coypu_builder.providers"
_PARSED: ContextVar[dict[tuple, Any] | None] = ContextVar("parsed_once", default=None)
_CACHE: ContextVar[ParseCache | None] = ContextVar("parse_cache", default=None)
_DIGESTS: ContextVar[dict[str, str] | None] = ContextVar("file_digests", default=None)
_CONSUMED: ContextVar[set[tuple] | None] = ContextVar("parse_consumed", default=None)
PARSE_CACHE_ENTRIES = 2  # T-163 contract 5: at most two parses are kept
PARSE_CACHE_BYTES = 512 * 1024 * 1024  # and at most this many bytes by the parse's own estimate
PARSE_CACHE_TTL_S = 600.0  # an import within ten minutes of the parse reuses it
_HASH_CHUNK = 1 << 20
_MISS = object()


def sha256_file(path: Path) -> str:
    """The SHA-256 of a file's bytes, read in chunks."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _digest_key(path: Path) -> str:
    return str(Path(path).absolute())


def known_digest(path: Path, digest: str) -> None:
    """Records the SHA-256 of a file that a staging or a listing has already hashed, for the current parse
    scope, so that the parse of it does not hash it again (T-163, F81)."""
    memo = _DIGESTS.get()
    if memo is not None:
        memo[_digest_key(path)] = digest


def content_digest(path: Path) -> str:
    """The SHA-256 of a file's bytes: the digest recorded for it in this parse scope, or else computed once
    and recorded. A parse is keyed on content, so the inspect and the import of one file meet whatever their
    paths are (T-163 contract 5, F81)."""
    key = _digest_key(path)
    memo = _DIGESTS.get()
    if memo is not None and key in memo:
        return memo[key]
    digest = sha256_file(path)
    if memo is not None:
        memo[key] = digest
    return digest


def parse_nbytes(value: object) -> int | None:
    """The size of a parse, in bytes, or None when the parse has no estimate and so is never cached. A parse
    that has its own estimate gives it as `cache_nbytes()` (the OSM XML parse does, T-163 F81). A
    `ParsedFile` has one: its `packed` arrays and its records blob."""
    estimate = getattr(value, "cache_nbytes", None)
    if callable(estimate):
        return int(estimate())
    packed = getattr(value, "packed", None)
    if packed is None or not dataclasses.is_dataclass(packed):
        return None
    total = 0
    for field in dataclasses.fields(packed):
        item = getattr(packed, field.name)
        if isinstance(item, np.ndarray):
            total += int(item.nbytes)
        elif isinstance(item, bytes):
            total += len(item)
    return total


class ParseCache:
    """Parses kept after their import run, so that an import reuses the parse its inspect made (T-163 contract
    5, F81). A parse is keyed on the file's content (its SHA-256), so the same bytes under another path, or a
    touched file, reuse it, and a file whose bytes change misses. The readers that parse through the cache are
    the packed vector readers, OSM XML, the shapefile and the GeoPackage. It holds at most
    `PARSE_CACHE_ENTRIES` entries and `PARSE_CACHE_BYTES` by `parse_nbytes`, least recently used first out,
    and a parse older than `PARSE_CACHE_TTL_S` is dropped when it is next looked for. Thread-safe.

    Known misses: a raster and a LAS file are not cached, so their inspect and import each read the file.
    OSM XML is cached only when its inspect ran under the kind of the import that follows
    (`runner.inspect_source`)."""

    def __init__(
        self,
        *,
        entries: int = PARSE_CACHE_ENTRIES,
        max_bytes: int = PARSE_CACHE_BYTES,
        ttl_s: float = PARSE_CACHE_TTL_S,
    ) -> None:
        self._entries = entries
        self._max_bytes = max_bytes
        self._ttl_s = ttl_s
        self._lock = threading.Lock()
        self._held: OrderedDict[tuple, tuple[Any, int, float]] = OrderedDict()
        self._total = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._held)

    @property
    def nbytes(self) -> int:
        with self._lock:
            return self._total

    def get(self, key: tuple) -> Any:
        """The parse held for `key`, or `_MISS`."""
        with self._lock:
            held = self._held.get(key)
            if held is None:
                return _MISS
            value, size, stored = held
            if time.monotonic() - stored > self._ttl_s:
                self._drop(key)
                return _MISS
            self._held.move_to_end(key)
            return value

    def offer(self, key: tuple, value: object) -> None:
        """Keeps `value` under `key` when it has an estimate no larger than the byte limit. Entries older than
        the TTL are dropped first, so an idle cache holds nothing past its time."""
        size = parse_nbytes(value)
        if size is None or size > self._max_bytes or self._entries <= 0:
            return
        with self._lock:
            self._expire()
            if key in self._held:
                self._drop(key)
            self._held[key] = (value, size, time.monotonic())
            self._total += size
            while len(self._held) > self._entries or self._total > self._max_bytes:
                oldest = next(iter(self._held))
                self._drop(oldest)

    def discard(self, key: tuple) -> None:
        """Drops the parse held for `key`, if any: an import that has used it no longer needs it."""
        with self._lock:
            if key in self._held:
                self._drop(key)

    def clear(self) -> None:
        with self._lock:
            self._held.clear()
            self._total = 0

    def _expire(self) -> None:
        now = time.monotonic()
        for key in [key for key, (_value, _size, stored) in self._held.items() if now - stored > self._ttl_s]:
            self._drop(key)

    def _drop(self, key: tuple) -> None:
        _value, size, _stored = self._held.pop(key)
        self._total -= size


PARSE_CACHE = (
    ParseCache()
)  # the process's parses across import runs; a session passes its own to `parse_scope`


@contextmanager
def parse_scope(cache: ParseCache | None = PARSE_CACHE, *, consume: bool = False) -> Iterator[None]:
    """One import run: a file that its reader is asked about twice, the inspect and the read, is parsed once
    inside the scope (T-150, F8). With `cache` (T-163, F81) a parse is also kept for the next scope, so that
    an import reuses the parse of its inspect. Outside a scope every call parses again.

    With `consume` (an import run), each parse the scope uses is dropped from `cache` when the scope ends: an
    import is the last use of its inspect's parse, so the cache keeps nothing after it."""
    token = _PARSED.set({})
    cache_token = _CACHE.set(cache)
    digest_token = _DIGESTS.set({})
    consumed: set[tuple] = set()
    consumed_token = _CONSUMED.set(consumed if consume else None)
    try:
        yield
    finally:
        _CONSUMED.reset(consumed_token)
        _DIGESTS.reset(digest_token)
        _CACHE.reset(cache_token)
        _PARSED.reset(token)
        if cache is not None:
            for key in consumed:
                cache.discard(key)


def in_parse_scope() -> bool:
    """True inside a `parse_scope`, where a parse is memoised and its key is worth computing."""
    return _PARSED.get() is not None


def parsed_once[T](key: tuple, parse: Callable[[], T]) -> T:
    """The result of `parse`, computed once per `key` inside the current `parse_scope`, and kept by the
    scope's
    cache when it has one."""
    memo = _PARSED.get()
    if memo is None:
        return parse()
    if key in memo:
        return memo[key]
    cache = _CACHE.get()
    consumed = _CONSUMED.get()
    if cache is not None:
        held = cache.get(key)
        if held is not _MISS:
            memo[key] = held
            if consumed is not None:
                consumed.add(key)
            return held
    value = parse()
    memo[key] = value
    if cache is not None:
        cache.offer(key, value)
        if consumed is not None:
            consumed.add(key)
    return value


class ReaderFailure(Exception):
    """A reader or provider raised something other than a `ValueError` or `OSError`, or returned something
    malformed: a bug in the plugin, not bad input. The handlers map this to `E_INTERNAL`."""


@dataclass(frozen=True)
class CrsTransform:
    """Raw source coordinates -> project CRS, as resolved from the confirmed import settings.

    Calling it with `(n, 2)` or `(n, 3)` source tokens (the first two columns in the source's file order, the
    third a height) returns the same shape in the project CRS: tokens are scaled by `linear_unit_m`, read as
    (E, N) through the coordinate-order rule of `coypu_io_landxml/dialects.py`, then reprojected. Heights are
    only scaled, never transformed (Phase 1).
    """

    source_crs: ProjectCRS
    project_crs: ProjectCRS
    coordinate_order: str
    linear_unit_m: float
    effective_crs: str  # what was used, as a string
    declared_crs: str | None
    description: str  # pyproj's operation description, or "none" for an identical CRS
    accuracy_m: float | None
    warnings: tuple[str, ...] = ()
    native_order: str = "NE"  # what `coordinate_order="auto"` means for this reader: "NE" or "EN"
    warning_refs: tuple[MessageRef, ...] = ()  # the keyed form of each warning, parallel to it (T-250)

    @property
    def identical(self) -> bool:
        return self.source_crs == self.project_crs

    def __call__(self, points: np.ndarray) -> np.ndarray:
        pts = np.asarray(points, dtype=np.float64)
        width = pts.shape[-1] if pts.ndim == 2 else 0
        if width not in (2, 3):
            raise ValueError(f"expected (n, 2) or (n, 3) points, got shape {pts.shape}")
        scaled = pts * self.linear_unit_m
        en = resolve_coordinates(scaled[:, :2], self.source_crs, self.coordinate_order, self.native_order)
        if not self.identical:
            e, n = self.project_crs.from_crs(self.source_crs.crs, en[:, 0], en[:, 1])
            en = np.column_stack([e, n])
        return en if width == 2 else np.column_stack([en, scaled[:, 2]])


@dataclass(frozen=True)
class SourcePlace:
    """How a photogrammetric mesh is placed (T-319): by the offset file `file`, by its "own" coordinates, or
    by an "insertion" point that the user still has to give. `point` is where, in the file's coordinates: the
    mesh's origin for an offset, its middle for its own."""

    how: str  # "offset" | "own" | "insertion"
    point: tuple[float, float, float] | None = None
    file: str | None = None


@dataclass(frozen=True)
class InspectReport:
    format_id: str
    kind: SourceKind
    declared_crs: str | None
    extent: tuple[float, float, float, float] | None  # east first, in the declared CRS, or raw if none
    counts: Mapping[str, int]  # e.g. {"points": 433396}
    suggested: ImportSettings
    licence_hint: str | None
    warnings: tuple[str, ...]
    # A raster's sample type, when the reader has one (F51): a confirmed nodata is cast to it before it is
    # compared and recorded. None for every other source.
    nodata_dtype: str | None = None
    # the keyed form of each warning, parallel to `warnings` (ADR 0019); empty until the inspection gives them
    warning_refs: tuple[MessageRef, ...] = ()
    schema: str | None = None  # the file's schema when its format has one, e.g. "IFC4X3_ADD2" (T-226)
    place: SourcePlace | None = None  # a photogrammetric mesh's (T-319); None for every other source


@dataclass(frozen=True)
class ImportedObject:
    key: str
    content_hash: str
    payload: object  # reader-specific; T-131 defines terrain payloads


class SourceReader(Protocol):
    format_id: str
    kinds: frozenset[SourceKind]
    suffixes: tuple[str, ...]

    def sniff(self, path: Path) -> bool: ...

    def inspect(self, path: Path) -> InspectReport: ...

    def read(
        self, path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
    ) -> Iterable[ImportedObject]: ...


class SourceProvider(Protocol):
    provider_id: str
    title: str  # the name the dialog shows
    description: str  # one plain-language sentence: what the data is, its resolution, its coverage
    kinds: frozenset[SourceKind]
    licence: str
    attribution: str
    # A snapshot provider's source embeds the bytes it fetched, so an open reads them and never fetches (T-156
    # A2). A provider without the attribute is not a snapshot (`io/providers.is_snapshot`).
    snapshot: bool

    def inspect(self, query: Mapping[str, Any]) -> InspectReport: ...

    def fetch(self, query: Mapping[str, Any], cache_dir: Path) -> list[Path]:
        """Download into `cache_dir`; the files then go through the readers."""
        ...

    # A non-snapshot provider may also implement `cached(query, cache_dir, recorded) -> list[Path]`: the files
    # of `query` from `cache_dir` alone, checked against the `recorded` SHA-256 digests, for an open whose
    # service cannot be reached (F58). It raises `fetch.CacheMiss` naming the first file it lacks.


_READERS: dict[str, SourceReader] = {}
_PROVIDERS: dict[str, SourceProvider] = {}


PROVIDER_ID_FORM = re.compile(r"[a-z0-9-]{1,64}")  # a provider id: lower-case ASCII letters, digits, hyphens


def register_reader(reader: SourceReader) -> None:
    format_id = getattr(reader, "format_id", None)
    if not isinstance(format_id, str) or not format_id:
        raise ValueError("a reader needs a non-empty string format_id")
    if not reader_name_usable(format_id):
        raise ValueError(
            f"reader format_id must be at most {READER_NAME_MAX} printable characters; a project refuses it"
        )
    for attribute in ("kinds", "suffixes", "sniff", "inspect", "read"):
        if not hasattr(reader, attribute):
            raise ValueError(f"reader '{format_id}' lacks '{attribute}'")
    suffixes = reader.suffixes
    if isinstance(suffixes, str) or not all(isinstance(x, str) for x in suffixes):
        raise ValueError(f"reader '{format_id}': suffixes must be a tuple of strings")
    malformed = [x for x in suffixes if x != x.lower() or not x.startswith(".") or len(x) < 2]
    if malformed:
        raise ValueError(
            f"reader '{format_id}': suffixes must be lower case with a leading dot, e.g. '.las'; "
            f"got {', '.join(repr(x) for x in malformed)}"
        )
    if format_id in _READERS:
        raise ValueError(f"a reader with format_id '{format_id}' is already registered")
    _READERS[format_id] = reader


def register_provider(provider: SourceProvider) -> None:
    provider_id = getattr(provider, "provider_id", None)
    if not isinstance(provider_id, str) or not provider_id:
        raise ValueError("a provider needs a non-empty string provider_id")
    if not PROVIDER_ID_FORM.fullmatch(provider_id):
        raise ValueError(
            f"provider_id '{provider_id}' must be lower-case ASCII letters, digits and hyphens, at most 64"
        )
    for attribute in ("kinds", "licence", "attribution", "inspect", "fetch"):
        if not hasattr(provider, attribute):
            raise ValueError(f"provider '{provider_id}' lacks '{attribute}'")
    if provider_id in _PROVIDERS:
        raise ValueError(f"a provider with provider_id '{provider_id}' is already registered")
    _PROVIDERS[provider_id] = provider


def readers() -> tuple[SourceReader, ...]:
    return tuple(_READERS.values())


def providers() -> tuple[SourceProvider, ...]:
    return tuple(_PROVIDERS.values())


def reader_for(path: Path, format_id: str | None = None, kind: SourceKind | None = None) -> SourceReader:
    """The reader for `path`: the one named by `format_id`, else the first registered reader (suffix matches
    first) whose `sniff` accepts the file. With `kind` and no `format_id`, the readers of that kind are tried
    first (T-134: a GeoTIFF is an imagery file for `kind = imagery`, a terrain file otherwise). A file that
    none of them recognises still gets the first other reader that does, so the caller's kind check can say
    what the mismatch is. Raises `ValueError` if none fits, and `ReaderFailure` if a `sniff` raised and no
    other reader matched."""
    if format_id is not None:
        reader = _READERS.get(format_id)
        if reader is None:
            known = ", ".join(sorted(_READERS)) or "none registered"
            raise ValueError(f"unknown format_id '{format_id}' (known: {known})")
        return reader
    suffix = Path(path).suffix.lower()

    def rank(reader: SourceReader) -> tuple[bool, bool]:
        return (
            kind is not None and kind not in reader.kinds,
            suffix not in {s.lower() for s in reader.suffixes},
        )

    broken: list[str] = []
    for reader in sorted(_READERS.values(), key=rank):
        try:
            if reader.sniff(Path(path)):
                return reader
        except Exception as exc:  # a plugin's bug must not take the connection down
            broken.append(f"reader '{reader.format_id}' sniff failed: {type(exc).__name__}: {exc}")
    if broken:
        raise ReaderFailure("; ".join(broken))
    name = Path(path).name
    if Path(path).is_file() and Path(path).stat().st_size == 0:
        raise keyed(MESSAGES, "source.empty_file", name=name)
    raise keyed(MESSAGES, "source.not_recognised", name=name)


@dataclass(frozen=True)
class PluginInfo:
    name: str  # entry-point name
    group: str  # "coypu_builder.readers" | "coypu_builder.providers"
    distribution: str
    version: str
    state: str  # "loaded" | "available" (not allow-listed) | "failed"
    error: str | None


def _instantiate(loaded: object) -> object:
    """An entry point may name a reader or provider instance, a class, or a zero-argument factory."""
    is_instance = hasattr(loaded, "format_id") or hasattr(loaded, "provider_id")
    if isinstance(loaded, type) or (callable(loaded) and not is_instance):
        return loaded()
    return loaded


def load_plugins(config: UserConfig) -> list[PluginInfo]:
    """Discover reader and provider entry points and import the allow-listed ones.

    A plugin that is not allow-listed is reported `available` and its `EntryPoint.load()` is never called. A
    plugin that raises while loading or registering is reported `failed` with its error; the rest still load.
    """
    allowed = set(config.plugins_allow)
    infos: list[PluginInfo] = []
    for group, register in ((READER_GROUP, register_reader), (PROVIDER_GROUP, register_provider)):
        try:
            discovered = sorted(entry_points(group=group), key=lambda e: e.name)
        except Exception as exc:  # corrupt package metadata
            error = f"cannot enumerate entry points: {type(exc).__name__}: {exc}"
            infos.append(PluginInfo(f"<{group}>", group, "", "", "failed", error))
            continue
        for ep in discovered:
            dist = getattr(ep, "dist", None)
            distribution = str(getattr(dist, "name", None) or "")
            version = str(getattr(dist, "version", None) or "")
            if ep.name not in allowed:
                infos.append(PluginInfo(ep.name, group, distribution, version, "available", None))
                continue
            try:
                register(_instantiate(ep.load()))
            except (Exception, SystemExit) as exc:
                error = f"{type(exc).__name__}: {exc}"
                infos.append(PluginInfo(ep.name, group, distribution, version, "failed", error))
            else:
                infos.append(PluginInfo(ep.name, group, distribution, version, "loaded", None))
    return infos


_PLUGIN_REPORT: tuple[list[PluginInfo], tuple[str, ...]] | None = None


def plugin_report() -> tuple[list[PluginInfo], tuple[str, ...]]:
    """(plugin infos, config warnings) for this process. The user config is read and the allow-listed plugins
    are loaded on the first call only."""
    global _PLUGIN_REPORT
    if _PLUGIN_REPORT is None:
        try:
            config, warnings = load_user_config()
            _PLUGIN_REPORT = (load_plugins(config), warnings)
        except Exception as exc:  # never let plugin loading stop the backend
            failed = PluginInfo("<plugins>", "", "", "", "failed", f"{type(exc).__name__}: {exc}")
            _PLUGIN_REPORT = ([failed], ())
    infos, warnings = _PLUGIN_REPORT
    return list(infos), warnings
