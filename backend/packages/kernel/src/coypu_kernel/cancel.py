"""One cancel-and-deadline token for every long operation (T-163, ADR 0013 section 8).

A token is cancelled by its owner or by its parent, and it expires when its deadline passes. A reader, a fetch
or a bake calls `check` between its units of work, and a back-off calls `wait` instead of sleeping, so a
cancel or an expired deadline is seen within one unit. The token is thread-safe. The module is pure: it uses
threading and time only, so the domain packages may import it."""

from __future__ import annotations

import math
import threading
import time
import weakref

# The default deadline of one parse or read, counted from its start (T-163): the one constant for all of them.
PARSE_DEADLINE_S = 120.0
# The time a parse may take per whole MiB of its file (T-251, F248). The fixture's 81 MB IFC export (77 MiB)
# took 100 s in a child on a quiet machine, and about 210 s in process under a full suite's load, 2.7 s per
# MiB: this is twice the slower, for a slower machine.
PARSE_S_PER_MIB = 5.5
MIB = 1024 * 1024


def parse_deadline_s(size_bytes: int, floor_s: float | None = None) -> float:
    """The deadline of a parse of a file of `size_bytes`: the larger of `floor_s` (by default
    `PARSE_DEADLINE_S`, read at the call) and `PARSE_S_PER_MIB` per whole MiB of the file. A file under one
    MiB keeps the floor as it is, so a shortened floor, negative or zero, stays a small file's deadline."""
    floor = PARSE_DEADLINE_S if floor_s is None else float(floor_s)
    whole = max(0, int(size_bytes)) // MIB
    if whole == 0:
        return floor
    return max(floor, PARSE_S_PER_MIB * whole)


def _limit_of(deadline_s: float, label: str) -> float:
    """The limit in seconds. A NaN is refused: no time passes it, so it would hide a missing limit (T-163)."""
    limit = float(deadline_s)
    if math.isnan(limit):
        raise ValueError(f"the deadline of '{label}' is NaN: give it a limit in seconds")
    return limit


class Cancelled(Exception):
    """The operation was cancelled by its token, or by a token above it."""


class DeadlineExceeded(Cancelled):
    """The operation ran past its token's deadline."""


class CancelToken:
    """A cancel flag and an optional deadline, shared across threads.

    `deadline_s` is the limit in seconds from now (None for no deadline); a negative limit has already passed.
    `label` names the operation in the messages of `check`.
    """

    def __init__(self, deadline_s: float | None = None, label: str = ""):
        self.label = label
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._children: weakref.WeakSet[CancelToken] = weakref.WeakSet()
        self._limit_s: float | None = None
        self._deadline: float | None = None
        if deadline_s is not None:
            self._limit_s = _limit_of(deadline_s, label)
            self._deadline = time.monotonic() + self._limit_s

    @property
    def cancelled(self) -> bool:
        """True once this token or a token above it has been cancelled. A deadline is not a cancel:
        `expired`."""
        return self._event.is_set()

    def expired(self) -> bool:
        """True once the deadline has passed."""
        return self._deadline is not None and time.monotonic() >= self._deadline

    def cancel(self) -> None:
        """Cancels this token and every child of it. Calling it again does nothing."""
        with self._lock:
            if self._event.is_set():
                return
            self._event.set()
            children = list(self._children)
        for child in children:
            child.cancel()

    def check(self) -> None:
        """Raises `Cancelled` when the token is cancelled, `DeadlineExceeded` when its deadline has passed.

        Both messages name `label` and, for a deadline, the limit, in the same words as the refusal of a parse
        that ran too long."""
        if self._event.is_set():
            raise Cancelled(f"{self._subject()} was cancelled")
        if self.expired():
            raise DeadlineExceeded(f"{self._subject()} took longer than {self._limit_s:g} s to read")

    def wait(self, seconds: float) -> bool:
        """Waits up to `seconds`, and returns at once when the token is cancelled or its deadline passes.

        Returns True when the token is then cancelled or expired, so a caller can call `check` and raise. A
        wait that runs its full course, with no cancel and no deadline, returns False."""
        end = time.monotonic() + max(0.0, float(seconds))
        if self._deadline is not None:
            end = min(end, self._deadline)
        # On Windows, Event.wait can return a few milliseconds early: wait again until the end has passed.
        while (remaining := end - time.monotonic()) > 0:
            if self._event.wait(remaining):
                break
        return self.cancelled or self.expired()

    def child(self, deadline_s: float | None = None, label: str | None = None) -> CancelToken:
        """A token that is cancelled with this one. Its deadline is the earlier of `deadline_s` from now
        and this token's deadline."""
        name = self.label if label is None else label
        token = CancelToken(None, name)
        now = time.monotonic()
        limit = None if deadline_s is None else _limit_of(deadline_s, name)
        own = None if limit is None else now + limit
        candidates = [d for d in (own, self._deadline) if d is not None]
        if candidates:
            token._deadline = min(candidates)
            token._limit_s = (
                limit
                if own is not None and (self._deadline is None or own <= self._deadline)
                else self._limit_s
            )
        with self._lock:
            if self._event.is_set():
                token._event.set()
            else:
                self._children.add(token)
        return token

    def remaining_s(self) -> float | None:
        """Seconds until the deadline, never negative; None when there is no deadline."""
        if self._deadline is None:
            return None
        return max(0.0, self._deadline - time.monotonic())

    def _subject(self) -> str:
        return f"'{self.label}'" if self.label else "the operation"
