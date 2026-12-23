"""Refusals of what the user gave (T-297): a coordinate reference system the app cannot build in, a folder
in place of a file, an empty or broken LandXML, a file that takes no write. Each says what to do instead, with
a key (ADR 0019)."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Final
from xml.etree.ElementTree import ParseError

from coypu_io_landxml.reader import LandXmlAlignment
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.messages import ErrorCode
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal

READ_ONLY_FILE_WHY: Final = "its file is read-only"
"""The phrase a refusal of changes gives for a project whose file is marked read-only."""


def crs_text(crs: ProjectCRS) -> str:
    return f"EPSG:{crs.epsg}" if crs.epsg is not None else crs.name


def project_crs(text: str) -> ProjectCRS:
    """The system `text` names, for a project: known, projected and in metres."""
    from pyproj.exceptions import ProjError  # deferred: pyproj is slow to import at start-up

    try:
        crs = ProjectCRS(text)
    except ProjError:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "crs.unknown", crs=text)) from None
    if not (crs.is_projected and crs.is_metric):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "crs.not_metres", crs=text, name=crs.name))
    return crs


def other_crs_warning(raws: Sequence[LandXmlAlignment], used: ProjectCRS) -> MessageError | None:
    """The warning of a file that names another system than the one its numbers are read in, or None. The
    codes of the Křovák system differ in the axes alone, which the reader settles itself."""
    epsg = next((raw.epsg for raw in raws if raw.epsg is not None), None)
    if epsg is None or epsg == used.epsg:
        return None
    declared = f"EPSG:{epsg}"
    from pyproj.exceptions import ProjError  # deferred, as above

    try:
        if used.is_krovak and ProjectCRS(declared).is_krovak:
            return None
    except ProjError:  # a code nobody knows is another system all the same
        pass
    return keyed(MESSAGES, "import.other_crs", declared=declared, used=crs_text(used))


def input_file(path: Path) -> Path:
    """`path` when it is a file; refused as a folder, or as missing."""
    if path.is_dir():
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "file.is_folder", name=path.name))
    if not path.is_file():
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "file.not_found", path=str(path)))
    return path


def not_xml(name: str, data: bytes, error: ParseError) -> ProtocolError:
    """The refusal of a LandXML file that is empty or is not whole XML."""
    if not data.strip():
        return refusal(ErrorCode.EMPTY, keyed(MESSAGES, "file.empty", name=name))
    line, column = error.position
    return refusal(
        ErrorCode.BAD_PARAMS, keyed(MESSAGES, "landxml.not_xml", name=name, line=line, column=column + 1)
    )


def is_read_only(path: Path) -> bool:
    """Whether `path` is a file that takes no write."""
    return path.is_file() and not os.access(path, os.W_OK)


def writable(path: Path) -> None:
    """Refuses to save over a read-only file."""
    if is_read_only(path):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "project.file_read_only", name=path.name))
