"""The text of a number cell, shared by the writers (T-213 contract 3).

A float is written by `repr`, the shortest text that reads back as the same float, so a report holds the
engine's value to the last bit. A `Decimal` is written as it is, in plain notation with its places (the
estimate's `"1250.40"` stays `"1250.40"`), and an integer in decimal digits. Nothing is rounded here: the
estimate rounded each line once, and a writer never rounds again.
"""

from __future__ import annotations

from decimal import Decimal


def number_text(value: int | float | Decimal) -> str:
    """The text of a number with a decimal point and no grouping."""
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        return repr(value)
    return str(int(value))
