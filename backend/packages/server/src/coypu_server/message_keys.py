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
    "recipe.step_shape": (
        "a step names one method, with optional 'as' and 'wait'; this step names {count} methods"
    ),
    "recipe.unknown_method": "unknown method '{method}'",
    "recipe.method_excluded": "method '{method}' cannot be named in a recipe: {reason}",
    "recipe.step_params": "the params of '{method}' must be a mapping",
    "recipe.symbol_undefined": "'{symbol}' is used before a step names it with 'as'",
    "recipe.symbol_duplicate": "the symbol '{symbol}' names two steps; each 'as' name is used once",
    "recipe.symbol_no_id": "the step named '{symbol}' created no entity to name",
    "recipe.symbol_no_field": "the step named '{symbol}' has no field '{field}'",
    "recipe.data_unset": "the recipe needs the variable {variable}, which is not set",
    "recipe.path_outside": (
        "'{path}' leaves the recipe's folder; only a path under the data folder (COYPU_DATA) may do that"
    ),
    "recipe.file_missing": "the file '{path}' does not exist",
    "recipe.file_name": "a file reference must name a file, as text",
    "recipe.export_shape": "an export names one kind, with its options; this export names {count} kinds",
    "recipe.unknown_export": "unknown export '{kind}'",
    "recipe.export_options": "the options of export '{kind}' are not valid: {message}",
    "build.output_exists": "'{path}' exists; give --force to replace it",
    "build.output_folder": "the folder of '{path}' does not exist",
    "build.output_suffix": "the project file must end in {suffix}, got '{path}'",
    "build.step_failed": "step {index} (line {line}), {method}: {message}",
    "build.export_failed": "export '{kind}' failed: {message}",
    "build.time": "--time must be an ISO 8601 date and time, got '{text}'",
    # the work breakdown structure (T-210, ADR 0027 §6); the template's own refusals are the design package's
    "wbs.bad_code": "a code is 1 to 32 characters: a letter or a digit, then letters, digits, '.', '_' or "
    "'-'",
    "wbs.bad_name": "a name is 1 to 200 characters",
    "wbs.code_taken": "the code '{code}' is already used in the tree",
    "wbs.unknown_node": "no WBS node '{id}' in the project",
    "wbs.unknown_entity": "'{id}' is not a design row of the project",
    "wbs.in_use": "{count} design rows use the node or its descendants: reassign them to another node first",
    "wbs.move_into_self": "a node cannot move under itself or under one of its descendants",
    "wbs.reassign_into_subtree": "the node that takes the rows cannot be one of the nodes being deleted",
    "wbs.apply_one_of": "give the template's text or its hash, not both and not neither",
    "wbs.template_unknown": "the project holds no WBS template with hash '{hash}'",
    "wbs.definition": "the WBS template does not load (line {line}, column {column}): {message}",
}


def refusal(code: ErrorCode, error: MessageError) -> ProtocolError:
    """The wire refusal of a keyed error: its code, its English and its key with the named values."""
    return ProtocolError(code, error.message, key=error.key, args=error.message_args)


def refusal_of(code: ErrorCode, exc: BaseException) -> ProtocolError:
    """The wire refusal of `exc`: keyed when it is a keyed error, otherwise its text with no key."""
    if isinstance(exc, MessageError):
        return refusal(code, exc)
    return ProtocolError(code, str(exc))
