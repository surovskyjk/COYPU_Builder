"""The schema registry: JSON Schemas per kind and major version, validation with positions, and migration (ADR
0016).

A kind is registered once per major version, with its JSON Schema, which documents the format. `validate`
checks
a definition first against the schema of its own major version, so its errors point at its own lines. An older
major is then migrated in memory, one registered step at a time, and the result is checked against the newest
schema. The file on disk is not changed. A file of a newer major is refused.
"""

from __future__ import annotations

import copy
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

from coypu_params.errors import DefinitionError
from coypu_params.loader import MESSAGE_LIMIT, QUOTE_LIMIT, SCHEMA_KEY, SchemaId, locate

if TYPE_CHECKING:
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import ValidationError

    from coypu_params.loader import Definition

MigrateFrom = Callable[[dict[str, Any]], Mapping[str, Any]]

_KIND: Final = re.compile(r"[a-z][a-z0-9_-]*")


@dataclass(frozen=True)
class _Version:
    validator: Draft202012Validator
    migrate_from: MigrateFrom | None


def _pointer(path: Sequence[str | int]) -> str:
    return "".join("/" + str(segment).replace("~", "~0").replace("/", "~1") for segment in path)


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


class Schema:
    """The registry of kinds. Register a JSON Schema per kind and major version, then validate definitions."""

    def __init__(self) -> None:
        self._kinds: dict[str, dict[int, _Version]] = {}

    def register(
        self,
        kind: str,
        major: int,
        json_schema: Mapping[str, Any],
        migrate_from: MigrateFrom | None = None,
    ) -> None:
        """Register `coypu/<kind>/<major>`.

        `migrate_from` turns the data of major - 1 into the data of `major`. It receives a copy of the plain
        data,
        and returns the new mapping; the registry sets the `schema` key itself.
        """
        if _KIND.fullmatch(kind) is None:
            raise ValueError(f"'{kind}' is not a kind; use lower-case letters, digits and hyphens")
        if isinstance(major, bool) or not isinstance(major, int) or major < 1:
            raise ValueError("a major version is an integer from 1")
        if major == 1 and migrate_from is not None:
            raise ValueError("the first major version has no earlier version to migrate from")
        versions = self._kinds.get(kind, {})
        if major in versions:
            raise ValueError(f"coypu/{kind}/{major} is already registered")
        from jsonschema import Draft202012Validator  # deferred: about half a second at start-up (ADR 0012)
        from jsonschema.exceptions import SchemaError

        try:
            Draft202012Validator.check_schema(json_schema)
        except SchemaError as error:
            raise ValueError(
                f"the JSON Schema of coypu/{kind}/{major} is not valid: {error.message}"
            ) from error
        versions[major] = _Version(Draft202012Validator(json_schema), migrate_from)
        self._kinds[kind] = versions

    def validate(self, definition: Definition) -> dict[str, Any]:
        """Check a definition and return its data, migrated in memory to the newest registered major version.

        Raises DefinitionError with the JSON pointer and the line of the offending node in the file.
        """
        kind = definition.schema.kind
        versions = self._kinds.get(kind)
        if not versions:
            raise self._error(definition, (SCHEMA_KEY,), f"no schema is registered for the kind '{kind}'")
        current = max(versions)
        major = definition.schema.major
        if major > current:
            raise self._error(
                definition,
                (SCHEMA_KEY,),
                f"{definition.schema} is newer than this build reads (up to coypu/{kind}/{current}); "
                "upgrade the application",
            )
        if major not in versions:
            raise self._error(definition, (SCHEMA_KEY,), f"no schema is registered for {definition.schema}")
        data = definition.data
        own_errors = list(versions[major].validator.iter_errors(data))
        if own_errors:
            raise self._schema_error(definition, own_errors, f"{definition.schema}: ")
        for step in range(major + 1, current + 1):
            entry = versions.get(step)
            if entry is None or entry.migrate_from is None:
                raise self._error(
                    definition,
                    (SCHEMA_KEY,),
                    f"{definition.schema} cannot be migrated: no migration to coypu/{kind}/{step}",
                )
            data = self._migrate(definition, entry.migrate_from, data, kind, step)
        errors = list(versions[current].validator.iter_errors(data))
        if errors:
            raise self._schema_error(definition, errors, f"after migration to coypu/{kind}/{current}: ")
        return data

    def _migrate(
        self,
        definition: Definition,
        migrate_from: MigrateFrom,
        data: dict[str, Any],
        kind: str,
        step: int,
    ) -> dict[str, Any]:
        target = f"coypu/{kind}/{step}"
        try:
            migrated = migrate_from(copy.deepcopy(data))
        except Exception as error:
            raise self._error(
                definition,
                (SCHEMA_KEY,),
                f"{definition.schema} cannot be migrated to {target}: {type(error).__name__}",
            ) from error
        if not isinstance(migrated, Mapping):
            raise self._error(
                definition, (SCHEMA_KEY,), f"the migration to {target} did not return a mapping"
            )
        result = dict(migrated)
        result[SCHEMA_KEY] = str(SchemaId(kind=kind, major=step))
        return result

    def _schema_error(
        self, definition: Definition, errors: list[ValidationError], context: str
    ) -> DefinitionError:
        from jsonschema.exceptions import best_match  # deferred with the rest of jsonschema (ADR 0012)

        worst = best_match(errors)
        if worst is None:
            return self._error(definition, (), "the data is not valid")
        path: list[str | int] = list(worst.absolute_path)
        at_key = False
        if worst.validator == "additionalProperties" and isinstance(worst.instance, Mapping):
            properties = worst.schema.get("properties", {})
            unexpected = next((key for key in worst.instance if key not in properties), None)
            if unexpected is not None:
                path = [*path, str(unexpected)]
                at_key = True
                message = f"unknown key '{_cut(str(unexpected), QUOTE_LIMIT)}'"
        if not at_key:
            message = self._describe(worst)
        line, column = locate(definition.document, path, at_key=at_key)
        text = f"{context}{_pointer(path) or 'the document'}: {message}"
        return DefinitionError(definition.source, line, column, _cut(text, MESSAGE_LIMIT))

    @staticmethod
    def _describe(error: ValidationError) -> str:
        if isinstance(error.instance, str) and len(error.instance) > QUOTE_LIMIT:
            return (
                f"the text is {len(error.instance)} characters long, "
                f"and the rule '{error.validator}' is not met"
            )
        return error.message

    def _error(self, definition: Definition, path: Sequence[str | int], message: str) -> DefinitionError:
        line, column = locate(definition.document, path)
        return DefinitionError(definition.source, line, column, _cut(message, MESSAGE_LIMIT))


class LazySchema:
    """A registry built on its first use (ADR 0012), so a module-level registry costs nothing at import.

    `build` registers the kinds. Their JSON Schemas are checked and compiled when a definition is first
    validated.
    """

    def __init__(self, build: Callable[[], Schema]) -> None:
        self._build = build
        self._lock = threading.Lock()
        self._built: Schema | None = None

    def validate(self, definition: Definition) -> dict[str, Any]:
        """Check a definition as `Schema.validate` does."""
        return self._schema().validate(definition)

    def _schema(self) -> Schema:
        with self._lock:
            if self._built is None:
                self._built = self._build()
            return self._built
