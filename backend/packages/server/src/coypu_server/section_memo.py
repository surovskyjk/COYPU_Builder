"""The parses of a project's section texts (T-254, F278): `sections.section_by_ref` parses the project's copy
of a section once per text, not on every call. A corridor build reads its sections once per region, and one
parse takes about a quarter of a second.

The memo is keyed by the SHA-256 of the text itself, so an edited section, whose text is new, is parsed anew
whatever its name. It belongs to the project of one session (`ProjectState.section_parses`), so no session
reads another's parses, and it holds at most `MEMO_LIMIT` texts, dropping the least recently used.
"""

from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable

MEMO_LIMIT = 64
"""The most texts a memo holds: a project uses a handful of sections, a long editing session a few dozen."""


def text_key(text: str) -> str:
    """The SHA-256 of `text` as UTF-8, in hex."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class SectionMemo[T]:
    """What `parse` made of each text, by the text's SHA-256. Safe to call from worker threads: a corridor
    build runs off the event loop."""

    def __init__(self, limit: int = MEMO_LIMIT) -> None:
        self.limit = limit
        self._held: OrderedDict[str, T] = OrderedDict()
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return len(self._held)

    def parsed(self, text: str, parse: Callable[[str], T]) -> T:
        """`parse(text)`, made once per text while the memo holds it."""
        key = text_key(text)
        with self._lock:
            if key in self._held:
                self._held.move_to_end(key)
                return self._held[key]
        value = parse(text)
        with self._lock:
            self._held[key] = value
            self._held.move_to_end(key)
            while len(self._held) > self.limit:
                self._held.popitem(last=False)
        return value
