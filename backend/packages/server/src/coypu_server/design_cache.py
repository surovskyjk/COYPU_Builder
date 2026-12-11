"""The evaluations of the alignment designs of a project, cached by each design's content hash (ADR 0013 §4,
ADR 0015 decision 1; T-173).

An evaluation is derived data: it is recomputed from the design, and never written to the file. The cache is
keyed by the hash of the design's canonical text, which holds every field the evaluation reads (the cant too),
so an undo that restores a design finds the evaluation it had. It keeps the newest 64 evaluations of each
design and drops the least recently used beyond that. A preview runs on a worker thread, so every access is
guarded by a lock.
"""

from __future__ import annotations

import threading
from collections import OrderedDict

from coypu_design.alignment.alignment_design import AlignmentDesign, Evaluation, evaluate_full
from coypu_document.design_codec import design_key

EVALUATIONS_PER_DESIGN = 64


class EvaluationCache:
    """The evaluations of each design, by content hash, least recently used first."""

    def __init__(self, per_design: int = EVALUATIONS_PER_DESIGN) -> None:
        self._limit = per_design
        self._by_design: dict[str, OrderedDict[str, Evaluation]] = {}
        self._lock = threading.Lock()

    def get(self, design_id: str, key: str) -> Evaluation | None:
        with self._lock:
            entries = self._by_design.get(design_id)
            if entries is None:
                return None
            evaluation = entries.get(key)
            if evaluation is not None:
                entries.move_to_end(key)
            return evaluation

    def put(self, design_id: str, key: str, evaluation: Evaluation) -> None:
        with self._lock:
            entries = self._by_design.setdefault(design_id, OrderedDict())
            entries[key] = evaluation
            entries.move_to_end(key)
            while len(entries) > self._limit:
                entries.popitem(last=False)

    def drop(self, design_id: str) -> None:
        with self._lock:
            self._by_design.pop(design_id, None)

    def count(self, design_id: str) -> int:
        """How many evaluations the design holds (for tests and the bound)."""
        with self._lock:
            entries = self._by_design.get(design_id)
            return 0 if entries is None else len(entries)


def evaluation_of(cache: EvaluationCache, design_id: str, design: AlignmentDesign) -> Evaluation:
    """The evaluation of `design`: the cached one when its content hash is held, else a fresh one, which
    is cached. Raises `Infeasible` for a design that cannot be built."""
    key = design_key(design)
    cached = cache.get(design_id, key)
    if cached is not None:
        return cached
    evaluation = evaluate_full(design)
    cache.put(design_id, key, evaluation)
    return evaluation
