"""The project's own file on the wire (T-342): whether another program has replaced it since the session read
or wrote it. `PROJECT_FILE_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module
imports `spec.py` only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability

PROJECT_FILE_STATES = ("unsaved", "same", "replaced", "missing", "unknown")
"""`unsaved`: the project has no file yet. `same`: the file holds what the session read or wrote. `replaced`:
it holds another content. `missing`: no file is there. `unknown`: it could not be read now."""


class ProjectFileStateResult(msgspec.Struct, frozen=True):
    path: str | None  # as in `project.get`
    state: str  # one of PROJECT_FILE_STATES
    found: str = ""  # with `replaced`, the SHA-256 of the content that is there now


PROJECT_FILE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="project.file_state",
        summary=(
            "Whether the project's file on disk is still the one the session opened or last saved. The size, "
            "the time and the file's id are compared first, and the content only when one of them differs, "
            "so a touched file is still the `same`. `state` is `unsaved`, `same`, `replaced`, `missing` or "
            "`unknown`; with `replaced`, `found` is the SHA-256 of the content that is there now. A save "
            "over a replaced file is refused with `E_FILE_REPLACED` (`project.save`). Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=ProjectFileStateResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BUSY),
    ),
)
