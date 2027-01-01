"""The recovery copies of unsaved work on the wire (T-326, ADR 0014 §6).

`RECOVERY_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py`
only. All four are the app's own: every other connection is refused them.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability

FILE_STATES = ("same", "changed", "missing", "none")
UNKEPT = ("", "waiting", "lost")


class ProjectCloseParams(msgspec.Struct, frozen=True):
    keep: bool  # keep unsaved changes as a recovery copy; false after the user chose not to save


class ProjectCloseResult(msgspec.Struct, frozen=True):
    kept: bool  # whether there was unsaved work and a copy of it was made
    recovery_id: str = ""  # that copy
    # One of UNKEPT: why unsaved work has no copy. "waiting": it could not be moved now, and stays where the
    # next start keeps and offers it; "lost": it could not be kept at all; "": nothing was unsaved, or kept
    unkept: str = ""


class RecoveryCopyDTO(msgspec.Struct, frozen=True):
    recovery_id: str
    name: str
    path: str  # the project's file, or "" for one that was never saved
    kept_at: float  # seconds since 1970
    size_bytes: int
    # one of FILE_STATES: the project's file now, against the one the work began from; "missing" also when its
    # drive does not answer
    file_state: str


class RecoveryListResult(msgspec.Struct, frozen=True):
    copies: tuple[RecoveryCopyDTO, ...]
    waiting: int = (
        0  # projects whose unsaved work could not be moved to a copy yet; the next start tries again
    )


class RecoveryParams(msgspec.Struct, frozen=True):
    recovery_id: str


class RecoveryDeleteResult(msgspec.Struct, frozen=True):
    deleted: bool


def recovery_methods(project_result: type) -> tuple[MethodSpec, ...]:
    """The methods. `project_result` is what `project.open` answers, which `messages.py` defines."""
    refusals = (ErrorCode.BAD_PARAMS, ErrorCode.NO_SESSION, ErrorCode.FORBIDDEN, ErrorCode.BUSY)
    return (
        MethodSpec(
            name="project.close",
            summary=(
                "Close the project before the app ends (T-326). With `keep`, unsaved changes are kept as a "
                "recovery copy, which the next start offers; without it they are dropped. `unkept` says why "
                "unsaved changes have no copy. The file's lock is "
                "released. The app's own connection only."
            ),
            stability=Stability.INTERNAL,
            mutates=True,
            params=ProjectCloseParams,
            result=ProjectCloseResult,
            errors=refusals,
        ),
        MethodSpec(
            name="recovery.list",
            summary=(
                "The recovery copies of unsaved work, newest first (T-326), after the unsaved work of every "
                "backend that died has been kept as one. The app's own connection only."
            ),
            stability=Stability.INTERNAL,
            mutates=False,
            params=None,
            result=RecoveryListResult,
            errors=refusals,
        ),
        MethodSpec(
            name="recovery.open",
            summary=(
                "Open a recovery copy in place of the project (T-326), as `project.open` opens a file. The "
                "project is unsaved. It has its file's path when that file is as it was and can be locked; "
                "otherwise it has none, and a warning says why, so that a save asks for a name. The copy is "
                "deleted once the project is open. The app's own connection only."
            ),
            stability=Stability.INTERNAL,
            mutates=True,
            params=RecoveryParams,
            result=project_result,
            errors=(*refusals, ErrorCode.NOT_FOUND, ErrorCode.INTERNAL),
        ),
        MethodSpec(
            name="recovery.delete",
            summary="Delete a recovery copy (T-326). The app's own connection only.",
            stability=Stability.INTERNAL,
            mutates=False,
            params=RecoveryParams,
            result=RecoveryDeleteResult,
            errors=(*refusals, ErrorCode.INTERNAL),
            effects=("file_write",),
        ),
    )
