"""The keyed sentences of the server (ADR 0019, T-184): the refusals the request handlers send.

A refusal is built from a `MessageError` (the kernel's keyed error). `refusal` gives its wire error
with the key and the named values, and `refusal_of` does the same for an error that may or may not be
keyed. The English of a key is byte-identical to the sentence the handler produced before it was keyed.
Keys that io-gis owns are rendered from io-gis's table, never copied here, so one key has one template.
"""

from __future__ import annotations

from typing import Final

from coypu_kernel.messages import MessageError
from coypu_protocol.messages import ErrorCode
from coypu_server.errors import ProtocolError

MESSAGES: Final[dict[str, str]] = {
    "envelope.no_project_crs": "project has no CRS; import an alignment first",
    "envelope.no_alignments": "project has no alignments",
    "envelope.unknown_alignment": "unknown alignment_id '{alignment_id}'",
    "envelope.alignment_ids_empty": "alignment_ids must not be empty",
    "envelope.epsg_required": "the project CRS has no EPSG code; pass epsg",
    "envelope.overwrite_refused": (
        "cannot write {path}: refusing to overwrite existing file(s): {names}; "
        "set overwrite (CLI: --force) to replace"
    ),
    "envelope.cannot_write": "cannot write {path}: {reason}",
    "output.path_not_absolute": "path must be absolute, got '{path}'",
    "output.path_in_repository": "path must be outside the repository ({root}): '{path}'",
    "junction.mode_mismatch": (
        "the design '{design}' is in mode '{design_mode}', but the junction family '{family}' takes designs "
        "in mode '{family_mode}'"
    ),
}


def refusal(code: ErrorCode, error: MessageError) -> ProtocolError:
    """The wire refusal of a keyed error: its code, its English and its key with the named values."""
    return ProtocolError(code, error.message, key=error.key, args=error.message_args)


def refusal_of(code: ErrorCode, exc: BaseException) -> ProtocolError:
    """The wire refusal of `exc`: keyed when it is a keyed error, otherwise its text with no key."""
    if isinstance(exc, MessageError):
        return refusal(code, exc)
    return ProtocolError(code, str(exc))
