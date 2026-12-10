"""Errors raised by the definition language (ADR 0016).

Every refusal of a file, of a form's change or of a schema check is a `DefinitionError`; the loader converts
any
other exception it meets into one, so no other exception escapes it.
"""

from __future__ import annotations


class ParamsError(Exception):
    """Base class of every error this package raises on purpose."""


class DefinitionError(ParamsError):
    """A definition breaks the language, its schema, the caps or the rules for its values.

    `line` and `column` are 1-based and point at the offending token or node; they are 1:1 when the position
    is
    not known.
    """

    def __init__(self, source: str, line: int, column: int, message: str) -> None:
        super().__init__(f"{source}:{line}:{column}: {message}")
        self.source = source
        self.line = line
        self.column = column
        self.message = message


class UnitError(ParamsError):
    """A unit is unknown, or a quantity operation has no defined result."""


class DimensionError(UnitError):
    """Two quantities with different dimensions meet in an operation that needs equal ones."""


class ExpressionError(ParamsError):
    """An expression is refused. `offset` is the 0-based character offset in the expression text."""

    def __init__(self, message: str, offset: int) -> None:
        super().__init__(f"{message} (offset {offset})")
        self.message = message
        self.offset = offset


class ExpressionSyntaxError(ExpressionError):
    """The text is not in the expression grammar, exceeds a cap, or mixes values and conditions."""


class ExpressionDimensionError(ExpressionError):
    """Operands of different dimensions meet, or a function gets an argument of the wrong dimension."""


class ExpressionEvaluationError(ExpressionError):
    """The expression is well formed but has no value: a division by zero, an unknown name, a missing table
    entry, or a result that is not finite."""
