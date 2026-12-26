"""A section's expressions at many stations at once (T-320).

`Rows` is a value with one SI number for each station, beside the one-value `Quantity`. `evaluate_rows` gives
an expression's value in a scope that holds either kind. Each row is, to the bit, the number `Expr.evaluate`
gives with that row's values: the same operations in the same order, and an `if`'s branch and the right side
of `and` and `or` computed only in the rows that take them. What arrays cannot do as the scalar evaluator does
(a power, a trigonometric function, a rounding), and every refusal, goes through the scalar evaluator itself,
once for each distinct row."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np

from coypu_params import Dimension, Expr, Quantity
from coypu_params.expr import Binary, Call, Compare, Conditional, Logic, Lookup, Name, Node, Not, Unary
from coypu_params.units import ABS_TOLERANCE, REL_TOLERANCE


@dataclass(frozen=True, eq=False)
class Rows:
    """One SI number for each place, all of one dimension."""

    value: np.ndarray  # (n,)
    dimension: Dimension


Value = Quantity | Rows
RowScope = Mapping[str, Value | Mapping[str, Quantity]]
_Number = float | np.ndarray


@functools.lru_cache(maxsize=4096)
def _part(node: Node) -> Expr:
    """A node as an expression of its own, with the names it reads."""
    found: set[str] = set()
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, Name | Lookup):
            found.add(item.name if isinstance(item, Name) else item.table)
        elif isinstance(item, Unary | Not):
            stack.append(item.operand)
        elif isinstance(item, Binary | Compare | Logic):
            stack += [item.left, item.right]
        elif isinstance(item, Conditional):
            stack += [item.condition, item.then, item.otherwise]
        elif isinstance(item, Call):
            stack += item.args
    return Expr(text="", root=node, names=frozenset(found))


class _NotInBulk(Exception):
    """A row the arrays cannot answer; the scalar evaluator does, with its own refusal."""


def evaluate_rows(expr: Expr, scope: RowScope) -> Value:
    """The value of `expr` in `scope`: `Rows` when it reads a value that is, else `Expr.evaluate`'s."""
    varying = {name for name in expr.names if isinstance(scope.get(name), Rows)}
    if not varying:
        return expr.evaluate(scope)
    first = {name: _row(scope[name], 0) for name in expr.names if name in scope}
    dimension = expr.evaluate(first).dimension
    size = len(scope[next(iter(varying))].value)
    try:
        with np.errstate(all="ignore"):
            found = _value(expr.root, _Scope(scope, varying), np.arange(size))
    except _NotInBulk:
        found = _by_row(expr.root, _Scope(scope, varying), np.arange(size))
    return Rows(np.broadcast_to(np.asarray(found, dtype=np.float64), (size,)), dimension)


@dataclass(frozen=True)
class _Scope:
    held: RowScope
    varying: set[str]

    def of(self, node: Node) -> list[str]:
        return sorted(_part(node).names & self.varying)


def _row(value: Value | Mapping[str, Quantity], at: int) -> Quantity | Mapping[str, Quantity]:
    return Quantity(float(value.value[at]), value.dimension) if isinstance(value, Rows) else value


def _by_row(node: Node, scope: _Scope, at: np.ndarray) -> np.ndarray:
    """The scalar evaluator once for each distinct row of the values `node` reads."""
    names = scope.of(node)
    columns = np.column_stack([scope.held[name].value[at] for name in names])
    _, first, inverse = np.unique(columns, axis=0, return_index=True, return_inverse=True)
    found = np.empty(len(first))
    for k in np.argsort(first):
        row = {**scope.held, **{name: _row(scope.held[name], int(at[first[k]])) for name in names}}
        found[k] = _part(node).evaluate(row).value
    return found[inverse.reshape(-1)]


def _value(node: Node, scope: _Scope, at: np.ndarray) -> _Number:
    """The number of a value node at the rows `at`; one number when it reads nothing that varies."""
    if not scope.of(node):
        return _part(node).evaluate(scope.held).value
    if isinstance(node, Name):
        return scope.held[node.name].value[at]
    if isinstance(node, Unary):
        value = _value(node.operand, scope, at)
        return -value if node.op == "-" else value
    if isinstance(node, Conditional):
        held = _holds(node.condition, scope, at)
        if not isinstance(held, np.ndarray):
            return _value(node.then if held else node.otherwise, scope, at)
        out = np.empty(len(at))
        for mask, branch in ((held, node.then), (~held, node.otherwise)):
            if mask.any():
                out[mask] = _value(branch, scope, at[mask])
        return out
    if isinstance(node, Binary) and node.op != "^":
        left, right = _value(node.left, scope, at), _value(node.right, scope, at)
        return _finite(_binary(node.op, left, right))
    if isinstance(node, Call) and node.function in ("min", "max", "abs", "sqrt", "clamp", "lerp"):
        return _finite(_call(node.function, [_value(a, scope, at) for a in node.args]))
    return _by_row(node, scope, at)


def _finite(value: _Number) -> _Number:
    if not np.isfinite(value).all():
        raise _NotInBulk
    return value


def _binary(op: str, left: _Number, right: _Number) -> _Number:
    if op == "+":
        return left + right
    if op == "-":
        return left - right
    if op == "*":
        return left * right
    if np.any(np.equal(right, 0.0)):
        raise _NotInBulk
    return left / right


def _less(a: _Number, b: _Number) -> np.ndarray:
    """`min(a, b)`, the first of two equal ones."""
    return np.where(np.less(b, a), b, a)


def _more(a: _Number, b: _Number) -> np.ndarray:
    return np.where(np.greater(b, a), b, a)


def _call(name: str, args: list[_Number]) -> _Number:
    if name in ("min", "max"):
        result = args[0]
        for other in args[1:]:
            result = _less(result, other) if name == "min" else _more(result, other)
        return result
    if name == "abs":
        return np.abs(args[0])
    if name == "sqrt":
        return np.sqrt(args[0])  # a negative one is not finite, and the scalar evaluator refuses it
    if name == "lerp":
        start, end, weight = args
        return start + (end - start) * weight
    value, low, high = args
    if np.any(np.greater(low, high)):
        raise _NotInBulk
    return _less(_more(value, low), high)


def _holds(node: Node, scope: _Scope, at: np.ndarray) -> bool | np.ndarray:
    """The truth of a condition node at the rows `at`; one truth when it reads nothing that varies."""
    if not scope.of(node):
        return _part(node).test(scope.held)
    if isinstance(node, Not):
        held = _holds(node.operand, scope, at)
        return ~held if isinstance(held, np.ndarray) else not held
    if isinstance(node, Compare):
        return _compared(node.op, _value(node.left, scope, at), _value(node.right, scope, at))
    if isinstance(node, Logic):
        left = np.broadcast_to(_holds(node.left, scope, at), at.shape)
        still_open = left if node.op == "and" else ~left  # only there does the right side count
        out = left.copy()
        if still_open.any():
            out[still_open] = _holds(node.right, scope, at[still_open])
        return out
    held = np.broadcast_to(_holds(node.condition, scope, at), at.shape)
    out = np.empty(len(at), dtype=bool)
    for mask, branch in ((held, node.then), (~held, node.otherwise)):
        if mask.any():
            out[mask] = _holds(branch, scope, at[mask])
    return out


def _compared(op: str, left: _Number, right: _Number) -> np.ndarray:
    """`expr._compare` on arrays: `<=` holds at a limit within `approximately_equal`, and `<` does not."""
    size = np.maximum(np.abs(left), np.abs(right))
    equal = np.abs(left - right) <= np.maximum(REL_TOLERANCE * size, ABS_TOLERANCE)
    if op in ("==", "!="):
        return equal if op == "==" else ~equal
    ahead = np.less(left, right) if op[0] == "<" else np.greater(left, right)
    return ahead | equal if op.endswith("=") else ahead & ~equal
