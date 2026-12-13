"""What the session derives from a project's junctions (T-187): parsed families, solutions, the derived
networks and the preview coalescing.

A solution is keyed by everything it is computed from: the family's and the turnout family's hashes, the
placement, and the content keys of the designs it is placed on, so an edit never serves a solution solved
before it and an undo finds the one it had. A derived network is keyed by the document revision, the variant
and the mode.
"""

from __future__ import annotations

import asyncio
import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from typing import Any

SOLUTIONS = 256
FAMILIES = 64


@dataclass
class JunctionCache:
    solutions: OrderedDict[Hashable, Any] = field(default_factory=OrderedDict)
    families: OrderedDict[str, Any] = field(default_factory=OrderedDict)
    networks: dict[tuple[str, str], tuple[int, Any]] = field(default_factory=dict)
    network_builds: int = 0  # how many derived networks were built (for tests)
    preview_seq: int = 0
    preview_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _held(self, table: OrderedDict, key: Hashable, build: Callable[[], Any], limit: int) -> Any:
        with self._lock:
            if key in table:
                table.move_to_end(key)
                return table[key]
        value = build()
        with self._lock:
            table[key] = value
            table.move_to_end(key)
            while len(table) > limit:
                table.popitem(last=False)
        return value

    def solution(self, key: Hashable, build: Callable[[], Any]) -> Any:
        return self._held(self.solutions, key, build, SOLUTIONS)

    def family(self, sha256: str, build: Callable[[], Any]) -> Any:
        return self._held(self.families, sha256, build, FAMILIES)

    def network(self, revision: int, variant_id: str, mode: str, build: Callable[[], Any]) -> Any:
        """The derived network of a variant and a mode at a document revision, built when not held."""
        key = (variant_id, mode)
        with self._lock:
            held = self.networks.get(key)
            if held is not None and held[0] == revision:
                return held[1]
        value = build()
        with self._lock:
            self.networks[key] = (revision, value)
            self.network_builds += 1
        return value
