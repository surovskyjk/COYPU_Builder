"""The definition language of COYPU Builder (ADR 0016): restricted YAML, schemas, safe expressions and units.

The package is a leaf. It imports no other Builder package (ADR 0012), and it does no I/O: the loader takes
text.
"""

from coypu_params.errors import (
    DefinitionError,
    DimensionError,
    ExpressionDimensionError,
    ExpressionError,
    ExpressionEvaluationError,
    ExpressionSyntaxError,
    ParamsError,
    UnitError,
)
from coypu_params.expr import Expr, compile_expr
from coypu_params.loader import Definition, SchemaId, dump, load, parse_schema_id
from coypu_params.schema import Schema
from coypu_params.units import Dimension, Quantity, Unit, quantity, ratio, to_unit, unit

__all__ = [
    "Definition",
    "DefinitionError",
    "Dimension",
    "DimensionError",
    "Expr",
    "ExpressionDimensionError",
    "ExpressionError",
    "ExpressionEvaluationError",
    "ExpressionSyntaxError",
    "ParamsError",
    "Quantity",
    "Schema",
    "SchemaId",
    "Unit",
    "UnitError",
    "compile_expr",
    "dump",
    "load",
    "parse_schema_id",
    "quantity",
    "ratio",
    "to_unit",
    "unit",
]
