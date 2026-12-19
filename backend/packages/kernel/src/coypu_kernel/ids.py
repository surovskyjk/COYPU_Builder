"""Entity identity and the id source (ADR 0028 §3).

`new_id()` returns the next id of the active source as a `uuid.UUID`. The default source is random (UUID v4).
Under a seeded source, the server sets a scope around each method (`method_scope`), and an id is
`uuid5(namespace, "<history position>:<sha256 of method and canonical params>:<k>")`, so the same command at
the same history position gives the same ids in the app and in the CLI. Outside a method's scope a seeded
source raises: an id made there is a bug.

ADR 0005 maps these to IFC GlobalId via ifcopenshell.guid.compress at export time — that mapping lives in io/,
never here, since domain/ stays free of optional heavy dependencies.
"""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Final, Protocol

EntityId = str


IDS_MESSAGES: Final[dict[str, str]] = {
    "ids.too_many": "a process job made more ids than it was given",
    "ids.outside_method": "an id was made outside a method under a seeded id source",
    "ids.handoff_outside_method": "a process job hands ids over only inside a method under a seeded source",
}


class IdOutsideScopeError(RuntimeError):
    """An id was made under a seeded source outside any method's scope (a bug to find, ADR 0028 §3). `key`
    names the sentence in `IDS_MESSAGES`; the sentence is the message."""

    def __init__(self, key: str) -> None:
        super().__init__(IDS_MESSAGES[key])
        self.key = key


class IdSource(Protocol):
    def new(self) -> uuid.UUID: ...


class RandomIdSource:
    """The default source: a random UUID v4 for every id."""

    def new(self) -> uuid.UUID:
        return uuid.uuid4()


class _Scope:
    """The ids one method has made, from index 0, under one history position and one method and params."""

    def __init__(self, namespace: uuid.UUID, prefix: str, start: int = 0, limit: int | None = None) -> None:
        self.namespace = namespace
        self.prefix = prefix
        self.limit = limit
        self._next = start
        self._lock = threading.Lock()  # a worker thread of the method mints from the same counter

    def take(self) -> uuid.UUID:
        with self._lock:
            index = self._next
            if self.limit is not None and index >= self.limit:
                raise IdOutsideScopeError("ids.too_many")
            self._next = index + 1
        return uuid.uuid5(self.namespace, f"{self.prefix}:{index}")

    def reserve(self, count: int) -> tuple[int, int]:
        """The indices `[start, start + count)` taken from this scope, for a process job (`scope_handoff`)."""
        with self._lock:
            start = self._next
            self._next = start + count
        return start, start + count


class SeededIdSource:
    """The ids of a seed: reproducible, so one seed gives one set of ids for one history (ADR 0028 §3).

    The namespace is the UUID made from the first 16 bytes of the SHA-256 of the seed text."""

    def __init__(self, seed: str) -> None:
        self.seed = seed
        self.namespace = uuid.UUID(bytes=hashlib.sha256(seed.encode("utf-8")).digest()[:16])

    def new(self) -> uuid.UUID:
        scope = _SCOPE.get()
        if scope is None:
            raise IdOutsideScopeError("ids.outside_method")
        return scope.take()


_RANDOM = RandomIdSource()
_ACTIVE: ContextVar[IdSource | None] = ContextVar("coypu_id_source", default=None)
_SCOPE: ContextVar[_Scope | None] = ContextVar("coypu_id_scope", default=None)
_process_source: IdSource = _RANDOM


def random_source() -> RandomIdSource:
    return RandomIdSource()


def seeded_source(seed: str) -> SeededIdSource:
    return SeededIdSource(seed)


def active_source() -> IdSource:
    """The source `new_id` reads: the one `use_id_source` set in this context, else the process's."""
    current = _ACTIVE.get()
    return _process_source if current is None else current


def set_process_source(source: IdSource) -> None:
    """Sets the source of every context that has none of its own (the app's backend, seeded for tests)."""
    global _process_source
    _process_source = source


@contextmanager
def use_id_source(source: IdSource) -> Iterator[IdSource]:
    token = _ACTIVE.set(source)
    try:
        yield source
    finally:
        _ACTIVE.reset(token)


def canonical_params(params: Any) -> str:
    """The params of a method as the history stores them: sorted keys, `ensure_ascii` off."""
    return json.dumps(params or {}, sort_keys=True, ensure_ascii=False)


def scope_prefix(history_cursor: int, method: str, params: Any) -> str:
    """The key of one method run's ids: `<history position>:<sha256 of method and canonical params>`."""
    digest = hashlib.sha256((method + canonical_params(params)).encode("utf-8")).hexdigest()
    return f"{history_cursor}:{digest}"


def scoped_id(source: SeededIdSource, history_cursor: int, method: str, params: Any, index: int) -> uuid.UUID:
    """The id a method run at `history_cursor` with `params` makes as its `index`-th under `source` (from 0):
    the same value `new_id` gives inside that run's scope. A recipe's `$symbol#index` reads it (T-231 B)."""
    return uuid.uuid5(source.namespace, f"{scope_prefix(history_cursor, method, params)}:{index}")


@contextmanager
def method_scope(history_cursor: int, method: str, params: Any) -> Iterator[None]:
    """Sets the id scope of one method run: its history position, its name and its params. Nothing changes
    under a random source, so the scope costs nothing in the app unless it is seeded."""
    source = active_source()
    if not isinstance(source, SeededIdSource):
        yield
        return
    token = _SCOPE.set(_Scope(source.namespace, scope_prefix(history_cursor, method, params)))
    try:
        yield
    finally:
        _SCOPE.reset(token)


def new_id() -> uuid.UUID:
    return active_source().new()


@dataclass(frozen=True)
class ScopeHandoff:
    """The ids a process job may make: a block of indices reserved from the parent's scope, with the seed and
    the scope's prefix, so the child makes the same ids the parent would have made at those indices."""

    seed: str
    prefix: str
    start: int
    stop: int


def scope_handoff(count: int) -> ScopeHandoff:
    """Reserves `count` ids of the current method's scope for a process job, and returns what the job needs.
    The parent's later ids go past the block, so no index is made twice."""
    source = active_source()
    scope = _SCOPE.get()
    if not isinstance(source, SeededIdSource) or scope is None:
        raise IdOutsideScopeError("ids.handoff_outside_method")
    start, stop = scope.reserve(count)
    return ScopeHandoff(seed=source.seed, prefix=scope.prefix, start=start, stop=stop)


@contextmanager
def resume_scope(handoff: ScopeHandoff) -> Iterator[None]:
    """In a process job: the ids of the block the parent reserved, from the handoff alone."""
    source = SeededIdSource(handoff.seed)
    scope = _Scope(source.namespace, handoff.prefix, start=handoff.start, limit=handoff.stop)
    token_source = _ACTIVE.set(source)
    token_scope = _SCOPE.set(scope)
    try:
        yield
    finally:
        _SCOPE.reset(token_scope)
        _ACTIVE.reset(token_source)
