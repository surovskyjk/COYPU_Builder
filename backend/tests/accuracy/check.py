"""One way to state a result of the audit (T-309): the quantity, the worst value found and what practice
needs. `pytest tests/accuracy -s` prints the lines `docs/data-contracts/accuracy.md` quotes."""

from __future__ import annotations


def within(quantity: str, worst: float, need: float, unit: str = "mm") -> None:
    print(f"\n  {quantity}: {worst:.3g} {unit} (needs {need:g} {unit})", end="")
    assert worst <= need, f"{quantity}: {worst:.6g} {unit} is more than the {need:g} {unit} practice needs"
