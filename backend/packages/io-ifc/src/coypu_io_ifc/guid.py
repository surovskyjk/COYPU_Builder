"""The IFC GlobalId of an entity and of an object that is not an entity (ADR 0024 §4, T-222 contract 1).

Pure Python, so the module imports without ifcopenshell. `global_id` is the same arithmetic as
`ifcopenshell.guid.compress(uuid.UUID(entity_id).hex)`: the 128 bits are the 18 bytes of "0000" plus the id,
in base 64, minus the two leading characters, in the IFC alphabet. An id is parsed by `uuid.UUID`, so the
dashed text the server keeps and the 32 hex characters `kernel.ids` makes give one GlobalId (resolution R1).
"""

from __future__ import annotations

import base64
import binascii
import uuid
from typing import Final

from coypu_io_ifc.errors import refuse

_IFC_ALPHABET: Final = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
_STANDARD_ALPHABET: Final = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_TO_IFC: Final = str.maketrans(_STANDARD_ALPHABET, _IFC_ALPHABET)
_TO_STANDARD: Final = str.maketrans(_IFC_ALPHABET, _STANDARD_ALPHABET)
GLOBAL_ID_LENGTH: Final = 22


def _compress(hex32: str) -> str:
    raw = base64.b64encode(bytes.fromhex("0000" + hex32)).decode("ascii")
    return raw[2:].translate(_TO_IFC)


def global_id(entity_id: str) -> str:
    """The 22-character GlobalId of a UUID in either text form (dashed, or 32 hex characters)."""
    return _compress(uuid.UUID(entity_id).hex)


def global_id_for_path(project_id: str, path: str) -> str:
    """The GlobalId of an object that is not an entity: the UUID version 5 of its path, in the project's
    namespace. The path is built from entity ids, fixed words and indices only (ADR 0024 §4)."""
    return global_id(str(uuid.uuid5(uuid.UUID(project_id), path)))


def entity_id_of(global_id_text: str) -> uuid.UUID:
    """The UUID a GlobalId was made from: the inverse of `global_id`. Refuses a text that is not the GlobalId
    of any UUID, so a lookup never matches a value that could not have been written."""
    if len(global_id_text) != GLOBAL_ID_LENGTH:
        raise refuse("ifc.bad_global_id_length", count=len(global_id_text))
    standard = global_id_text.translate(_TO_STANDARD)
    try:
        hex32 = binascii.hexlify(base64.b64decode("AA" + standard)).decode("ascii")[4:]
    except (binascii.Error, ValueError):
        raise refuse("ifc.bad_global_id", text=global_id_text) from None
    if _compress(hex32) != global_id_text:
        raise refuse("ifc.bad_global_id", text=global_id_text)
    return uuid.UUID(hex32)
