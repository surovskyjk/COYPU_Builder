"""The readings of linked sources, kept per computer (T-312, ADR 0032, point 4).

A stored reading (T-181) is a record in the source's row and the products it names by their content. For a
linked source the project keeps the record only, and the products lie here, one file each, named by the
SHA-256 in their id. The cache is safe to delete: a source whose products are gone is read again from its
linked file, or opens unavailable with its reason when that file is not there.

The cache is bounded (`CAP_BYTES`): the products used longest ago go first. A product is written under a name
of its own and then renamed, and each is checked against its id when it is read, so a half-written or damaged
file is never taken for a reading.
"""

from __future__ import annotations

import contextlib
import os
import re
import tempfile
import threading
from collections.abc import Iterable, Mapping
from pathlib import Path

import numpy as np

from coypu_document import codec
from coypu_protocol import paths

CAP_BYTES = 10 * 10**9
SUFFIX = ".bin"
_PRODUCT = re.compile(r"arr:([0-9a-f]{64})", re.ASCII)
_GUARD = threading.Lock()


def readings_root() -> Path:
    return paths.cache_dir() / "readings"


def _file_of(product: str) -> Path | None:
    match = _PRODUCT.fullmatch(product)
    return None if match is None else readings_root() / f"{match.group(1)}{SUFFIX}"


def put(products: Mapping[str, bytes]) -> bool:
    """Keeps `products`, and whether every one is held now. A cache that cannot be written is no error: the
    source is read again later."""
    kept = True
    for product, data in products.items():
        target = _file_of(product)
        if target is None:
            kept = False
            continue
        try:
            if target.stat().st_size == len(data):
                os.utime(target)
                continue
        except OSError:
            pass
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(prefix=".reading-", dir=target.parent)
            try:
                with os.fdopen(handle, "wb") as sink:
                    sink.write(data)
                os.replace(temporary, target)
            except BaseException:
                Path(temporary).unlink(missing_ok=True)
                raise
        except OSError:
            kept = False
    _trim(set(products))
    return kept


def get(products: Iterable[str]) -> dict[str, bytes]:
    """The products this computer holds, each proven to be the content its id names. A damaged one is
    deleted."""
    found: dict[str, bytes] = {}
    for product in products:
        path = _file_of(product)
        if path is None:
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if codec.array_id(np.frombuffer(data, dtype=np.uint8)) != product:
            with contextlib.suppress(OSError):
                path.unlink()
            continue
        with contextlib.suppress(OSError):
            os.utime(path)
        found[product] = data
    return found


def _trim(keep: set[str]) -> None:
    """Deletes the products used longest ago until the cache is within its bound. Those of `keep`, which a
    source has just been given, stay."""
    kept_files = {path for path in map(_file_of, keep) if path is not None}
    with _GUARD:
        try:
            held = [(entry.stat(), Path(entry.path)) for entry in os.scandir(readings_root())]
        except OSError:
            return
        total = sum(state.st_size for state, _path in held)
        for state, path in sorted(held, key=lambda item: item[0].st_mtime_ns):
            if total <= CAP_BYTES:
                return
            if path in kept_files:
                continue
            with contextlib.suppress(OSError):
                path.unlink()
                total -= state.st_size
