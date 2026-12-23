"""Safe expressions of the definition language (ADR 0016 section 3).

An expression is tokenized, parsed by recursive descent into an AST of frozen nodes, checked for kinds, caps
and dimensions, and then evaluated by a whitelist. Python's `eval` is never used, and there is no attribute
access, no call outside `FUNCTIONS`, no loop and no string except a table key.

Values come in two kinds. A quantity has a value and a dimension. A condition is a boolean that comparisons
and `and`, `or`, `not` produce. The parser refuses a condition where a quantity is needed, and the static
check (`Expr.check`) runs before any value is computed: it walks every branch of every `if`, so a name that is
not in scope, or a dimension error, is refused even in a branch that is never taken.

Grammar, from the loosest binding to the tightest:

    or          := and ( "or" and )*
    and         := not ( "and" not )*
    not         := "not" not | comparison
    comparison  := additive ( ( "<" | "<=" | ">" | ">=" | "==" | "!=" ) additive )?
    additive    := multiplicative ( ( "+" | "-" ) multiplicative )*
    multiplicative := unary ( ( "*" | "/" ) unary )*
    unary       := ( "-" | "+" ) unary | power
    power       := primary ( "^" unary )?
    primary     := number unit? | "1" ":" number | name | name "(" arguments ")" | name "[" string "]"
                 | "(" or ")" | "if" or "then" or "else" or

A number takes an optional unit suffix, with or without a space. The untaken branch of `if`, and the right
operand of `and` or `or` when the left one decides the result, are not evaluated, but they are still checked.
"""

from __future__ import annotations

import functools
import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Context, Decimal
from fractions import Fraction
from typing import Any, Final

from coypu_params.errors import (
    DimensionError,
    ExpressionDimensionError,
    ExpressionError,
    ExpressionEvaluationError,
    ExpressionSyntaxError,
    UnitError,
)
from coypu_params.units import (
    DIMENSIONLESS,
    MAX_EXPONENT,
    Dimension,
    Quantity,
    approximately_equal,
    is_unit,
    quantity,
    ratio,
)

MAX_NODES: Final = 1000
MAX_DEPTH: Final = 32

FUNCTIONS: Final[Mapping[str, tuple[int, int | None]]] = {
    "min": (1, None),
    "max": (1, None),
    "abs": (1, 1),
    "sqrt": (1, 1),
    "sin": (1, 1),
    "cos": (1, 1),
    "tan": (1, 1),
    "atan2": (2, 2),
    "round": (1, 2),
    "clamp": (3, 3),
    "lerp": (3, 3),
}
_TRIGONOMETRIC: Final = {"sin": math.sin, "cos": math.cos, "tan": math.tan}
_PERCENT_UNITS: Final = ("%", "‰")

_KEYWORDS: Final = frozenset({"and", "or", "not", "if", "then", "else"})
_COMPARISONS: Final = ("<", "<=", ">", ">=", "==", "!=")
_TWO_CHAR_OPS: Final = ("<=", ">=", "==", "!=")
_ONE_CHAR_OPS: Final = frozenset("+-*/^()[],<>:")
_SPACE: Final = re.compile(r"[ \t\r\n]+")
_NUMBER: Final = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
_NAME: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_COMBINED_UNIT: Final = re.compile(r"(?:km/h|m/s\^2|m/s²|m/s)(?![A-Za-z0-9_])")
_STRING: Final = re.compile(r'"([^"\\\r\n]{0,64})"')
_DECIMAL: Final = Context(prec=120)

QUANTITY: Final = "quantity"
CONDITION: Final = "condition"


@dataclass(frozen=True)
class Number:
    number: float
    unit: str = ""
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Ratio:
    denominator: float
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Name:
    name: str
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Lookup:
    table: str
    key: str
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Unary:
    op: str
    operand: Node
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Not:
    operand: Node
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Binary:
    op: str
    left: Node
    right: Node
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Compare:
    op: str
    left: Node
    right: Node
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Logic:
    op: str
    left: Node
    right: Node
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Conditional:
    condition: Node
    then: Node
    otherwise: Node
    offset: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Call:
    function: str
    args: tuple[Node, ...]
    offset: int = field(default=0, compare=False)


Node = Number | Ratio | Name | Lookup | Unary | Not | Binary | Compare | Logic | Conditional | Call
ScopeValue = Quantity | Mapping[str, Quantity]
Scope = Mapping[str, ScopeValue]


@dataclass(frozen=True)
class _Token:
    kind: str
    text: str
    offset: int
    number: float = 0.0
    unit: str = ""


def _unit_after(text: str, position: int) -> tuple[str, int] | None:
    combined = _COMBINED_UNIT.match(text, position)
    if combined is not None:
        return combined.group(), combined.end()
    if position < len(text) and text[position] in _PERCENT_UNITS:
        return text[position], position + 1
    word = _NAME.match(text, position)
    if word is not None and is_unit(word.group()):
        return word.group(), word.end()
    return None


def _scan(text: str) -> Iterator[_Token]:
    position = 0
    length = len(text)
    while True:
        space = _SPACE.match(text, position)
        if space is not None:
            position = space.end()
        if position >= length:
            yield _Token("end", "", length)
            return
        number = _NUMBER.match(text, position)
        if number is not None:
            value = float(number.group())
            if not math.isfinite(value):
                raise ExpressionSyntaxError("the number is out of range", position)
            end = number.end()
            probe = end
            while probe < length and text[probe] in " \t":
                probe += 1
            found = _unit_after(text, probe)
            symbol = ""
            if found is not None:
                symbol, end = found
            yield _Token("number", text[position:end], position, number=value, unit=symbol)
            position = end
            continue
        word = _NAME.match(text, position)
        if word is not None:
            kind = "keyword" if word.group() in _KEYWORDS else "name"
            yield _Token(kind, word.group(), position)
            position = word.end()
            continue
        char = text[position]
        if char == '"':
            string = _STRING.match(text, position)
            if string is None:
                raise ExpressionSyntaxError(
                    "a string holds at most 64 characters, with no backslash, on one line", position
                )
            yield _Token("string", string.group(1), position)
            position = string.end()
            continue
        pair = text[position : position + 2]
        if pair in _TWO_CHAR_OPS:
            yield _Token("op", pair, position)
            position += 2
            continue
        if char in _ONE_CHAR_OPS:
            yield _Token("op", char, position)
            position += 1
            continue
        if char == "=":
            raise ExpressionSyntaxError("use '==' for equality", position)
        if char == ".":
            raise ExpressionSyntaxError("attribute access is not allowed", position)
        raise ExpressionSyntaxError(f"the character {char!r} is not allowed", position)


def _kind(node: Node) -> str:
    while isinstance(node, Conditional):
        node = node.then
    return CONDITION if isinstance(node, Not | Logic | Compare) else QUANTITY


def _children(node: Node) -> tuple[Node, ...]:
    if isinstance(node, Unary | Not):
        return (node.operand,)
    if isinstance(node, Binary | Compare | Logic):
        return (node.left, node.right)
    if isinstance(node, Conditional):
        return (node.condition, node.then, node.otherwise)
    if isinstance(node, Call):
        return node.args
    return ()


def _check_depth(root: Node) -> None:
    stack: list[tuple[Node, int]] = [(root, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise ExpressionSyntaxError(f"the expression nests deeper than {MAX_DEPTH} levels", node.offset)
        stack.extend((child, depth + 1) for child in _children(node))


def _names(root: Node) -> frozenset[str]:
    found: set[str] = set()
    stack: list[Node] = [root]
    while stack:
        node = stack.pop()
        if isinstance(node, Name):
            found.add(node.name)
        elif isinstance(node, Lookup):
            found.add(node.table)
        stack.extend(_children(node))
    return frozenset(found)


def _expect_kind(node: Node, kind: str, operator: str, offset: int) -> None:
    if _kind(node) == kind:
        return
    if kind == QUANTITY:
        raise ExpressionSyntaxError(f"'{operator}' needs values, found a condition", offset)
    raise ExpressionSyntaxError(f"'{operator}' needs a condition, found a value", offset)


class _Parser:
    def __init__(self, text: str) -> None:
        self._stream = _scan(text)
        self._token = next(self._stream)
        self._nodes = 0
        self._depth = 0

    def parse(self) -> Node:
        if self._token.kind == "end":
            raise ExpressionSyntaxError("the expression is empty", 0)
        root = self._or()
        if self._token.kind != "end":
            raise self._unexpected()
        _check_depth(root)
        return root

    def _advance(self) -> _Token:
        token = self._token
        if token.kind != "end":
            self._token = next(self._stream)
        return token

    def _is_op(self, *ops: str) -> bool:
        return self._token.kind == "op" and self._token.text in ops

    def _is_keyword(self, word: str) -> bool:
        return self._token.kind == "keyword" and self._token.text == word

    def _describe(self) -> str:
        if self._token.kind == "end":
            return "the end of the expression"
        return f"'{self._token.text}'"

    def _unexpected(self) -> ExpressionSyntaxError:
        return ExpressionSyntaxError(f"unexpected {self._describe()}", self._token.offset)

    def _expect_op(self, op: str) -> None:
        if not self._is_op(op):
            raise ExpressionSyntaxError(f"expected '{op}', found {self._describe()}", self._token.offset)
        self._advance()

    def _expect_keyword(self, word: str) -> None:
        if not self._is_keyword(word):
            raise ExpressionSyntaxError(f"expected '{word}', found {self._describe()}", self._token.offset)
        self._advance()

    def _make(self, node: Node, offset: int) -> Node:
        self._nodes += 1
        if self._nodes > MAX_NODES:
            raise ExpressionSyntaxError(f"the expression has more than {MAX_NODES} nodes", offset)
        return node

    def _enter(self, offset: int) -> None:
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise ExpressionSyntaxError(f"the expression nests deeper than {MAX_DEPTH} levels", offset)

    def _leave(self) -> None:
        self._depth -= 1

    def _or(self) -> Node:
        left = self._and()
        while self._is_keyword("or"):
            token = self._advance()
            right = self._and()
            _expect_kind(left, CONDITION, "or", token.offset)
            _expect_kind(right, CONDITION, "or", token.offset)
            left = self._make(Logic("or", left, right, token.offset), token.offset)
        return left

    def _and(self) -> Node:
        left = self._not()
        while self._is_keyword("and"):
            token = self._advance()
            right = self._not()
            _expect_kind(left, CONDITION, "and", token.offset)
            _expect_kind(right, CONDITION, "and", token.offset)
            left = self._make(Logic("and", left, right, token.offset), token.offset)
        return left

    def _not(self) -> Node:
        if self._is_keyword("not"):
            token = self._advance()
            self._enter(token.offset)
            operand = self._not()
            self._leave()
            _expect_kind(operand, CONDITION, "not", token.offset)
            return self._make(Not(operand, token.offset), token.offset)
        return self._comparison()

    def _comparison(self) -> Node:
        left = self._additive()
        if self._is_op(*_COMPARISONS):
            token = self._advance()
            right = self._additive()
            _expect_kind(left, QUANTITY, token.text, token.offset)
            _expect_kind(right, QUANTITY, token.text, token.offset)
            node = self._make(Compare(token.text, left, right, token.offset), token.offset)
            if self._is_op(*_COMPARISONS):
                raise ExpressionSyntaxError(
                    "comparisons cannot be chained; join them with 'and'", self._token.offset
                )
            return node
        return left

    def _additive(self) -> Node:
        left = self._multiplicative()
        while self._is_op("+", "-"):
            token = self._advance()
            right = self._multiplicative()
            left = self._binary(token, left, right)
        return left

    def _multiplicative(self) -> Node:
        left = self._unary()
        while self._is_op("*", "/"):
            token = self._advance()
            right = self._unary()
            left = self._binary(token, left, right)
        return left

    def _binary(self, token: _Token, left: Node, right: Node) -> Node:
        _expect_kind(left, QUANTITY, token.text, token.offset)
        _expect_kind(right, QUANTITY, token.text, token.offset)
        return self._make(Binary(token.text, left, right, token.offset), token.offset)

    def _unary(self) -> Node:
        if self._is_op("-", "+"):
            token = self._advance()
            self._enter(token.offset)
            operand = self._unary()
            self._leave()
            _expect_kind(operand, QUANTITY, token.text, token.offset)
            return self._make(Unary(token.text, operand, token.offset), token.offset)
        return self._power()

    def _power(self) -> Node:
        base = self._primary()
        if self._is_op("^"):
            token = self._advance()
            self._enter(token.offset)
            exponent = self._unary()
            self._leave()
            _expect_kind(base, QUANTITY, "^", token.offset)
            _expect_kind(exponent, QUANTITY, "^", token.offset)
            return self._make(Binary("^", base, exponent, token.offset), token.offset)
        return base

    def _primary(self) -> Node:
        token = self._token
        if token.kind == "number":
            self._advance()
            if token.unit in _PERCENT_UNITS and self._token.kind == "number":
                raise ExpressionSyntaxError(
                    "'%' after a number marks a percentage; there is no modulus operator", self._token.offset
                )
            if not token.unit and self._is_op(":"):
                return self._ratio(token)
            return self._make(Number(token.number, token.unit, token.offset), token.offset)
        if token.kind == "name":
            self._advance()
            if self._is_op("("):
                return self._call(token)
            if self._is_op("["):
                return self._lookup(token)
            return self._make(Name(token.text, token.offset), token.offset)
        if token.kind == "op" and token.text == "(":
            self._advance()
            self._enter(token.offset)
            inner = self._or()
            self._leave()
            self._expect_op(")")
            return inner
        if token.kind == "keyword" and token.text == "if":
            return self._conditional()
        if token.kind == "string":
            raise ExpressionSyntaxError(
                'a string is allowed only as a table key, as in name["key"]', token.offset
            )
        raise self._unexpected()

    def _ratio(self, left: _Token) -> Node:
        self._advance()
        if left.number != 1.0:
            raise ExpressionSyntaxError("a ratio is written 1:n", left.offset)
        if self._token.kind != "number" or self._token.unit:
            raise ExpressionSyntaxError("a ratio is written 1:n, with n a plain number", self._token.offset)
        denominator = self._advance()
        if denominator.number <= 0.0 or not math.isfinite(1.0 / denominator.number):
            raise ExpressionSyntaxError(
                "n in a ratio 1:n must be positive and not too small", denominator.offset
            )
        return self._make(Ratio(denominator.number, left.offset), left.offset)

    def _lookup(self, name: _Token) -> Node:
        self._advance()
        if self._token.kind != "string":
            raise ExpressionSyntaxError(
                'a table is read with a string key, as in name["key"]', self._token.offset
            )
        key = self._advance()
        self._expect_op("]")
        return self._make(Lookup(name.text, key.text, name.offset), name.offset)

    def _call(self, name: _Token) -> Node:
        if name.text not in FUNCTIONS:
            raise ExpressionSyntaxError(f"the function '{name.text}' is not allowed", name.offset)
        self._advance()
        self._enter(name.offset)
        arguments: list[Node] = []
        if not self._is_op(")"):
            arguments.append(self._or())
            while self._is_op(","):
                self._advance()
                arguments.append(self._or())
        self._leave()
        self._expect_op(")")
        low, high = FUNCTIONS[name.text]
        count = len(arguments)
        if count < low or (high is not None and count > high):
            expected = (
                f"{low}" if low == high else f"{low} to {high}" if high is not None else f"at least {low}"
            )
            raise ExpressionSyntaxError(
                f"'{name.text}' takes {expected} argument(s), found {count}", name.offset
            )
        for argument in arguments:
            _expect_kind(argument, QUANTITY, name.text, name.offset)
        return self._make(Call(name.text, tuple(arguments), name.offset), name.offset)

    def _conditional(self) -> Node:
        token = self._advance()
        self._enter(token.offset)
        condition = self._or()
        self._expect_keyword("then")
        then = self._or()
        self._expect_keyword("else")
        otherwise = self._or()
        self._leave()
        _expect_kind(condition, CONDITION, "if", token.offset)
        if _kind(then) != _kind(otherwise):
            raise ExpressionSyntaxError(
                "both branches of 'if' must be values, or both conditions", token.offset
            )
        return self._make(Conditional(condition, then, otherwise, token.offset), token.offset)


def _located(error: UnitError, offset: int) -> ExpressionError:
    if isinstance(error, DimensionError):
        return ExpressionDimensionError(str(error), offset)
    return ExpressionEvaluationError(str(error), offset)


def _scope_value(scope: Scope, name: str, offset: int) -> ScopeValue:
    try:
        return scope[name]
    except KeyError:
        raise ExpressionEvaluationError(f"unknown name '{name}'", offset) from None


def _table_entry(node: Lookup, scope: Scope) -> Quantity:
    table = _scope_value(scope, node.table, node.offset)
    if not isinstance(table, Mapping):
        raise ExpressionEvaluationError(f"'{node.table}' is not a table", node.offset)
    if node.key not in table:
        raise ExpressionEvaluationError(f"table '{node.table}' has no entry \"{node.key}\"", node.offset)
    entry = table[node.key]
    if not isinstance(entry, Quantity):
        raise ExpressionEvaluationError(f"entry \"{node.key}\" of '{node.table}' is not a value", node.offset)
    return entry


def _bounded(dimension: Dimension) -> Dimension:
    if not dimension.within_bounds():
        raise UnitError(f"a dimension exponent beyond {MAX_EXPONENT} is not supported")
    return dimension


def _is_bare_number(node: Node) -> bool:
    if isinstance(node, Number):
        return not node.unit
    if isinstance(node, Unary):
        return _is_bare_number(node.operand)
    return False


def _check(node: Node, scope: Scope) -> Dimension:
    """The dimension of a value node, or DIMENSIONLESS for a condition; raises for any dimension or name
    error."""
    try:
        return _check_node(node, scope)
    except UnitError as error:
        raise _located(error, node.offset) from error


def _check_node(node: Node, scope: Scope) -> Dimension:
    if isinstance(node, Number):
        return quantity(node.number, node.unit).dimension
    if isinstance(node, Ratio):
        return DIMENSIONLESS
    if isinstance(node, Name):
        value = _scope_value(scope, node.name, node.offset)
        if isinstance(value, Mapping):
            raise ExpressionEvaluationError(
                f"'{node.name}' is a table; read an entry as {node.name}[\"key\"]", node.offset
            )
        return value.dimension
    if isinstance(node, Lookup):
        return _table_entry(node, scope).dimension
    if isinstance(node, Unary):
        return _check(node.operand, scope)
    if isinstance(node, Not):
        _check(node.operand, scope)
        return DIMENSIONLESS
    if isinstance(node, Binary):
        return _check_binary(node, scope)
    if isinstance(node, Compare):
        left = _check(node.left, scope)
        right = _check(node.right, scope)
        if left != right:
            raise DimensionError(f"a comparison needs equal dimensions, found {left} and {right}")
        return DIMENSIONLESS
    if isinstance(node, Logic):
        _check(node.left, scope)
        _check(node.right, scope)
        return DIMENSIONLESS
    if isinstance(node, Conditional):
        _check(node.condition, scope)
        then = _check(node.then, scope)
        otherwise = _check(node.otherwise, scope)
        if then != otherwise:
            raise DimensionError(f"the branches of 'if' need equal dimensions, found {then} and {otherwise}")
        return then
    if isinstance(node, Call):
        return _check_call(node, scope)
    raise ExpressionEvaluationError("the expression has no value", node.offset)


def _check_binary(node: Binary, scope: Scope) -> Dimension:
    left = _check(node.left, scope)
    right = _check(node.right, scope)
    if node.op in ("+", "-"):
        if left != right:
            raise DimensionError(f"addition needs equal dimensions, found {left} and {right}")
        return left
    if node.op == "*":
        return _bounded(left.times(right))
    if node.op == "/":
        return _bounded(left.over(right))
    if not right.is_dimensionless:
        raise DimensionError(f"an exponent must be dimensionless, found {right}")
    if left.is_dimensionless:
        return DIMENSIONLESS
    exponent = _quantity(node.right, scope).value
    if not float(exponent).is_integer():
        raise DimensionError("a dimensioned quantity can only be raised to a whole power")
    if abs(exponent) > MAX_EXPONENT:
        raise UnitError(
            f"the exponent of a dimensioned quantity must be between -{MAX_EXPONENT} and {MAX_EXPONENT}"
        )
    return _bounded(left.power(Fraction(int(exponent))))


def _check_call(node: Call, scope: Scope) -> Dimension:
    name = node.function
    if name in _TRIGONOMETRIC and _is_bare_number(node.args[0]):
        raise DimensionError(f"{name} needs an angle: write 30 deg or 0.52 rad, not a bare number")
    dimensions = [_check(argument, scope) for argument in node.args]
    if name == "sqrt":
        return _bounded(dimensions[0].power(Fraction(1, 2)))
    if name in _TRIGONOMETRIC:
        if not dimensions[0].is_dimensionless:
            raise DimensionError(f"{name} needs a dimensionless angle, found {dimensions[0]}")
        return DIMENSIONLESS
    if name == "atan2":
        _require_equal(dimensions, "atan2")
        return DIMENSIONLESS
    if name in ("min", "max", "clamp"):
        _require_equal(dimensions, name)
    elif name == "round" and len(dimensions) == 2:
        _require_equal(dimensions, "round")
    elif name == "lerp":
        _require_equal(dimensions[:2], "lerp")
        if not dimensions[2].is_dimensionless:
            raise DimensionError(f"lerp needs a dimensionless weight, found {dimensions[2]}")
    return dimensions[0]


def _require_equal(dimensions: list[Dimension], operation: str) -> None:
    for other in dimensions[1:]:
        if other != dimensions[0]:
            raise DimensionError(f"{operation} needs equal dimensions, found {dimensions[0]} and {other}")


def _quantity(node: Node, scope: Scope) -> Quantity:
    try:
        return _quantity_value(node, scope)
    except UnitError as error:
        raise _located(error, node.offset) from error


def _quantity_value(node: Node, scope: Scope) -> Quantity:
    if isinstance(node, Number):
        return quantity(node.number, node.unit)
    if isinstance(node, Ratio):
        return ratio(node.denominator)
    if isinstance(node, Name):
        value = _scope_value(scope, node.name, node.offset)
        if isinstance(value, Mapping):
            raise ExpressionEvaluationError(
                f"'{node.name}' is a table; read an entry as {node.name}[\"key\"]", node.offset
            )
        return value
    if isinstance(node, Lookup):
        return _table_entry(node, scope)
    if isinstance(node, Unary):
        operand = _quantity(node.operand, scope)
        return operand.neg() if node.op == "-" else operand
    if isinstance(node, Binary):
        return _binary_value(node, scope)
    if isinstance(node, Conditional):
        chosen = node.then if _truth(node.condition, scope) else node.otherwise
        return _quantity(chosen, scope)
    if isinstance(node, Call):
        return _call(node, scope)
    raise ExpressionEvaluationError("the expression has no value", node.offset)


def _binary_value(node: Binary, scope: Scope) -> Quantity:
    left = _quantity(node.left, scope)
    right = _quantity(node.right, scope)
    if node.op == "+":
        return left.add(right)
    if node.op == "-":
        return left.sub(right)
    if node.op == "*":
        return left.mul(right)
    if node.op == "/":
        if right.value == 0.0:
            raise ExpressionEvaluationError("division by zero", node.offset)
        return left.div(right)
    return left.power(right)


def _truth(node: Node, scope: Scope) -> bool:
    try:
        return _truth_value(node, scope)
    except UnitError as error:
        raise _located(error, node.offset) from error


def _truth_value(node: Node, scope: Scope) -> bool:
    if isinstance(node, Not):
        return not _truth(node.operand, scope)
    if isinstance(node, Logic):
        if node.op == "and":
            return _truth(node.left, scope) and _truth(node.right, scope)
        return _truth(node.left, scope) or _truth(node.right, scope)
    if isinstance(node, Compare):
        left = _quantity(node.left, scope)
        right = _quantity(node.right, scope)
        left.same_dimension(right, "a comparison")
        return _compare(node.op, left.value, right.value)
    if isinstance(node, Conditional):
        chosen = node.then if _truth(node.condition, scope) else node.otherwise
        return _truth(chosen, scope)
    raise ExpressionEvaluationError("the expression is a value, not a condition", node.offset)


def _compare(op: str, left: float, right: float) -> bool:
    """Comparisons within `approximately_equal`: `<=` holds at a limit, and `<` does not."""
    if op == "==":
        return approximately_equal(left, right)
    if op == "!=":
        return not approximately_equal(left, right)
    if op == "<":
        return left < right and not approximately_equal(left, right)
    if op == "<=":
        return left < right or approximately_equal(left, right)
    if op == ">":
        return left > right and not approximately_equal(left, right)
    return left > right or approximately_equal(left, right)


def _extreme(values: list[Quantity], pick: Any) -> Quantity:
    return pick(values, key=lambda item: item.value)


def _call(node: Call, scope: Scope) -> Quantity:
    args = [_quantity(argument, scope) for argument in node.args]
    name = node.function
    if name == "min":
        return _extreme(args, min)
    if name == "max":
        return _extreme(args, max)
    if name == "abs":
        return Quantity(abs(args[0].value), args[0].dimension)
    if name == "sqrt":
        return args[0].sqrt()
    if name in _TRIGONOMETRIC:
        return Quantity(_TRIGONOMETRIC[name](args[0].value), DIMENSIONLESS)
    if name == "atan2":
        y, x = args
        if y.value == 0.0 and x.value == 0.0:
            raise UnitError("atan2 of zero and zero has no direction")
        return Quantity(math.atan2(y.value, x.value), DIMENSIONLESS)
    if name == "round":
        value = args[0]
        step = args[1].value if len(args) == 2 else None
        if step is not None and step <= 0.0:
            raise UnitError("the rounding step must be positive")
        return Quantity(_round_value(value.value, step), value.dimension)
    if name == "clamp":
        value, low, high = args
        if low.value > high.value:
            raise UnitError("clamp needs its lower bound not above its upper bound")
        return Quantity(min(max(value.value, low.value), high.value), value.dimension)
    if name == "lerp":
        start, end, weight = args
        return Quantity(start.value + (end.value - start.value) * weight.value, start.dimension)
    raise ExpressionEvaluationError(f"the function '{name}' is not allowed", node.offset)


def _round_value(value: float, step: float | None) -> float:
    """Round half away from zero, on the decimal digits of the inputs (`repr`).

    So 1.15 m rounded to a step of 0.1 m is 1.2 m, and 0.49999999999999994 rounds to 0.
    """
    if step is None:
        return float(Decimal(repr(value)).to_integral_value(rounding=ROUND_HALF_UP))
    whole = (_DECIMAL.divide(Decimal(repr(value)), Decimal(repr(step)))).to_integral_value(
        rounding=ROUND_HALF_UP
    )
    return float(_DECIMAL.multiply(whole, Decimal(repr(step))))


def render(node: Node) -> str:
    """Print an AST as text that parses back to the same AST: every compound is parenthesised."""
    if isinstance(node, Number):
        return repr(node.number) + (f" {node.unit}" if node.unit else "")
    if isinstance(node, Ratio):
        return f"1:{node.denominator!r}"
    if isinstance(node, Name):
        return node.name
    if isinstance(node, Lookup):
        return f'{node.table}["{node.key}"]'
    if isinstance(node, Unary):
        return f"({node.op}{render(node.operand)})"
    if isinstance(node, Not):
        return f"(not {render(node.operand)})"
    if isinstance(node, Binary | Compare | Logic):
        return f"({render(node.left)} {node.op} {render(node.right)})"
    if isinstance(node, Conditional):
        return f"(if {render(node.condition)} then {render(node.then)} else {render(node.otherwise)})"
    return f"{node.function}({', '.join(render(argument) for argument in node.args)})"


@dataclass(frozen=True)
class Expr:
    """A compiled, checked expression."""

    text: str
    root: Node
    names: frozenset[str]

    def check(self, scope: Scope) -> Dimension:
        """Check the expression against `scope` before any value is computed: every name and table entry in
        every branch must be in scope, and the operands of every operator, comparison and function must agree
        in dimension. The exponent of a dimensioned base is evaluated here, so it must be a number or a name
        with a value. Returns the dimension of a value (DIMENSIONLESS for a condition). Not cached: the tree
        has at most 1 000 nodes."""
        try:
            return _check(self.root, scope)
        except RecursionError:
            raise ExpressionEvaluationError("the expression is nested too deeply to check", 0) from None

    def evaluate(self, scope: Scope) -> Quantity:
        """The value of the expression. `scope` maps names to quantities, and tables to mappings of
        quantities."""
        self.check(scope)
        if _kind(self.root) != QUANTITY:
            raise ExpressionEvaluationError("the expression is a condition; use test()", self.root.offset)
        try:
            return _quantity(self.root, scope)
        except RecursionError:
            raise ExpressionEvaluationError("the expression is nested too deeply to evaluate", 0) from None

    def test(self, scope: Scope) -> bool:
        """The truth of a condition, for example `wheel_load > 120 kN`."""
        self.check(scope)
        if _kind(self.root) != CONDITION:
            raise ExpressionEvaluationError("the expression is a value; use evaluate()", self.root.offset)
        try:
            return _truth(self.root, scope)
        except RecursionError:
            raise ExpressionEvaluationError("the expression is nested too deeply to evaluate", 0) from None

    def render(self) -> str:
        return render(self.root)


def compile_expr(text: str) -> Expr:
    """Parse and check an expression. Raises `ExpressionSyntaxError` with the offset of the problem."""
    if not isinstance(text, str):
        raise TypeError("an expression is a string")
    return _compiled(text)


@functools.lru_cache(maxsize=4096)
def _compiled(text: str) -> Expr:
    """An expression never changes, and a catalogue repeats the same few thousand texts."""
    try:
        root = _Parser(text).parse()
    except RecursionError:
        raise ExpressionSyntaxError(f"the expression nests deeper than {MAX_DEPTH} levels", 0) from None
    return Expr(text=text, root=root, names=_names(root))
