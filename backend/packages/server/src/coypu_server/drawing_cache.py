"""The compositions cache of `drawing.compose` (T-215 B, contract 17, ADR 0013 §4).

A composition is keyed by what it reads: the sheet's record (the hash of its row), its template and its style
(by hash), the set layout digest (every sheet of its set, with its number, title, index and viewport targets)
and the content key (the variant's design rows other than sheet sets and sheets, with the project and variant
names and the terrain and context revisions). None of these is a document revision, so an undo finds the
composition of the earlier content again. The digest of a variant's rows is memoised per history position, so
the rows are hashed once for each
position the document reaches.

The cache holds the last `COMPOSITIONS` answers, least recently used first. A request for a sheet cancels the
composition of that sheet still running, so only the newest one finishes.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final

import numpy as np

from coypu_drafting.model import ComposedSheet
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry.alignment import Alignment

COMPOSITIONS: Final = 64
"""How many compositions the cache keeps (contract 17)."""
POSITIONS: Final = 16
"""How many content keys the memo keeps, one per history position recently read."""

CompositionKey = tuple[str, str, str, str, str, str]
"""(sheet id, sheet record hash, template hash, style hash, set layout digest, content key)."""


@dataclass(frozen=True, eq=False)
class Composition:
    """A finished composition: its answer (`drawing.compose`'s result, with `cached` false), its blobs, and
    the composed sheet that `drawing.pick` snaps to with the plan tracks it was composed from (T-216 B)."""

    result: dict[str, Any]
    blobs: dict[str, np.ndarray] = field(default_factory=dict)
    sheet: ComposedSheet | None = None
    tracks: Mapping[str, Alignment] = field(default_factory=dict)


@dataclass
class DrawingCache:
    """The compositions, the content keys by history position, and the composition in flight of each sheet."""

    size: int = COMPOSITIONS
    compositions: OrderedDict[CompositionKey, Composition] = field(default_factory=OrderedDict)
    contents: dict[tuple[str, int, int], str] = field(default_factory=dict)
    running: dict[str, CancelToken] = field(default_factory=dict)

    def lookup(self, key: CompositionKey) -> Composition | None:
        found = self.compositions.get(key)
        if found is not None:
            self.compositions.move_to_end(key)
        return found

    def holds(self, key: CompositionKey) -> bool:
        return key in self.compositions

    def store(self, key: CompositionKey, composition: Composition) -> None:
        self.compositions[key] = composition
        self.compositions.move_to_end(key)
        while len(self.compositions) > self.size:
            self.compositions.popitem(last=False)

    def rows_digest(self, position: tuple[int, int], variant_id: str, compute: Callable[[], str]) -> str:
        """The digest of a variant's design rows at a history position: computed once, then read from
        the memo."""
        memo_key = (variant_id, position[0], position[1])
        found = self.contents.get(memo_key)
        if found is None:
            if len(self.contents) >= POSITIONS:
                self.contents.clear()
            found = compute()
            self.contents[memo_key] = found
        return found

    def begin(self, sheet_id: str, token: CancelToken) -> None:
        """Registers the composition of a sheet that is starting. The one still running for it is
        cancelled."""
        earlier = self.running.get(sheet_id)
        if earlier is not None:
            earlier.cancel()
        self.running[sheet_id] = token

    def end(self, sheet_id: str, token: CancelToken) -> None:
        if self.running.get(sheet_id) is token:
            del self.running[sheet_id]
