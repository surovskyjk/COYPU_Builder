# Definition language: restricted YAML, schemas and safe expressions (T-171, ADR 0016)

What a definition file is, how it is read and written back, what a schema says, and what an expression may
contain. The code is the `coypu_params` package in `backend/packages/params/` (ADR 0012): `loader.py` for the
files, `schema.py` for the registry, `expr.py` for expressions, `units.py` for dimensions, `errors.py` for the
errors. The package is a leaf. It does no I/O: `load` takes text, and the caller names the source.

Every refusal is a `DefinitionError` (a file, a form's change, or a schema check) or an `ExpressionError` (an
expression), with a position. No other exception escapes the loader, the writer or the evaluator.

## The file

A definition is one YAML 1.2 document, restricted as follows. The loader refuses each construct below with its
position, and the error reads `source:line:column: message`.

| Refused | Example | Why |
|---|---|---|
| anchors and aliases | `a: &x 1`, `b: *x` | a definition must not share nodes |
| merge keys | `<<: {}` | the same reason |
| tags, on scalars and on collections | `a: !!str 1`, `a: !!seq [1]` | a tag can build an object |
| more than one document | `---` twice | one definition per file |
| text after `---` on its line | `--- {schema: …}` | the header starts on the next line |
| non-string keys | `1: x`, `true: x`, `~: x`, `? [a]` | keys must be strings |
| YAML 1.1 booleans as values | `a: yes`, `on`, `OFF`, `y`, `n` | the Norway trap |
| octal-looking numbers | `010`, `0755`, `-01` | write `0o10` or drop the zeros |
| YAML 1.1 number forms | `1_000`, `0b101` | not YAML 1.2 core |
| non-finite numbers | `.inf`, `-.inf`, `.nan` | a dimension needs a finite value |
| an integer of more than 18 digits | `1000000000000000000` | a larger one cannot be read exactly |
| a float of more than 17 significant digits | `3.1415926535897932384` | a longer one is not kept as written |
| duplicate keys | `a: 1` then `a: 2` in one mapping | the second would silently win |
| directives other than `%YAML 1.2` | `%TAG ! …`, `%YAML 1.1`, `%FOO` | refused on the directive's own line |
| a file over 1 MiB (UTF-8 bytes) | | the byte cap |
| a file over 25 000 lines | | the line cap |
| nesting deeper than 32 | | the depth cap |
| more than 25 000 nodes | | the node cap |
| text that is not valid Unicode | a lone surrogate | refused before any parse |

Plain scalars are typed by the YAML 1.2 core schema: `null`, `~`, the empty value; `true`, `false` in the
spellings `true`, `True`, `TRUE` and their `false` forms; decimal, `0o` octal and `0x` hexadecimal integers;
floats with a dot or an exponent. Every other plain scalar is a string, so `1:12`, `2020-01-01` and `plain text`
are strings. A quoted scalar is always a string. A YAML 1.1 boolean word used as a key (`yes: 1`) loads as the
string `yes`, which is the choice the loader makes. The byte order mark at the start is accepted and not written
back.

Two rules every file follows:

- The first key is `schema`, with the value `coypu/<kind>/<major>`, for example `schema: coypu/section/1`.
  `kind` is lower-case letters, digits, hyphens and underscores, starting with a letter. `major` is an integer
  from 1.
- Line breaks may be CR LF, CR, LF, NEL, LS or PS. Positions count all of them, as an editor does. The file is
  written with LF.

```yaml
# Section definition for a two-track formation
schema: coypu/section/1
name: Main line  # the base case
width: 3.5
height: 1.2

# slopes are ratios
slope: 1:12
layers:
  - name: ballast
    depth: 0.35
```

## Caps and the order of checks

The caps are checked in this order, and each one before the YAML parser does its work, so a hostile file costs
little:

1. the size in UTF-8 bytes (1 MiB), and the text is valid Unicode;
2. the number of lines (25 000), counting every line break above;
3. the directives, each on its own line;
4. the events of the parser: anchors, aliases, tags, keys, numbers, the node cap (25 000) and the depth (32);
5. the parse into the round-trip document, and the header.

The parser is quadratic on long runs of comment lines, which is why the line cap comes first.

Measured on the development machine (a shared machine, so the times vary a little): a valid file of 24 999 nodes
on one line loads in about 4.2 s, and one of 24 999 nodes and 24 999 lines in about 4.5 s. Both are under the 5 s
bound the tests use, with little margin. A file over a cap, or with a long run of comment lines, is refused in
well under a second.

## Reading, writing and editing

- `load(text, source=...)` returns a `Definition`: its `schema` (`SchemaId(kind, major)`), its `source`, the
  round-trip `document`, and `data`, a plain snapshot of the document.
- `dump(definition)` writes the document back. The text before the first content (the directives, the comments
  above `---`, and `---` itself) and the `...` line that ends the document are kept as they were. The body is
  written with the mapping indent, the sequence indent and the sequence offset of the file read.
- `definition.set(path, value)` changes one scalar. `path` is a JSON pointer such as `/width` or
  `/layers/1/depth`, or a tuple of keys. The key or list index must exist, except that a new key may be added to
  an existing mapping. The `schema` key is never set by `set`. Only scalars are stored: `None`, `bool`, an
  `int` of at most 18 digits, a finite `float`, or a `str` that is valid Unicode. A string the loader would refuse
  as plain (`yes`, `1_000`, `=`, `10`) is written in double quotes, so it reads back as the same string.

`set` never leaves a document that does not load. The change is made on a copy, the copy is dumped and loaded
again, and the new value must read back with the same type and value. If any of that fails, the document is
unchanged and a `DefinitionError` names the reason. A failure is never a plain Python exception.

### What a round trip keeps, and what it normalises

Kept exactly: the header comments, `---`, the directives, `...`, comments, key order, quoting, the indentation of
the mapping and of the sequences, and the text of every untouched value. A file the writer wrote dumps back to
the identical text. The first save of a hand-written file may normalise these, and only these:

- flow spacing: `[1,2,3]` is written `[1, 2, 3]`;
- a multi-line plain scalar is written on one line: `note: this is⏎  continued` becomes `note: this is continued`;
- a number with a `+` sign is written without it: `+5` becomes `5`;
- an explicit null (`~`, `null`) is written as an empty value, because the round-trip library does not keep the
  spelling of a null.

## Schemas

A kind is registered with `Schema.register(kind, major, json_schema, migrate_from=None)`. The JSON Schema is
Draft 2020-12, and it documents the format. The registry checks it when it is registered, and refuses a second
registration of the same kind and major. `schemas/example_section.json` is an example, used by the tests and this
document only. Real kinds are registered by the tasks that own them.

`Schema.validate(definition)` returns the data, and it checks in this order:

1. the file against the schema of its own major version, so every error points at a position in the file;
2. for an older major, each registered migration in turn, in memory. A migration that raises, or that returns
   something other than a mapping, is a `DefinitionError` that names the step. The file on disk is not changed;
3. the migrated data against the schema of the newest major.

Errors:

- a file of a newer major than the registry knows is refused: the application must be upgraded;
- a kind that is not registered is refused, and so is a missing migration step;
- an unknown key is reported at its own line, for example `section.yaml:5:1: coypu/section/1: unknown key 'colour'`;
- a schema error reads `coypu/section/1: /width: 'wide' is not of type 'number'`, with the pointer and the line
  in the file's terms. A text longer than 80 characters is described by its length rather than quoted.

## Expressions

An expression is a string in a small language. `compile_expr(text)` parses and checks it, and returns an `Expr`.
`Expr.check(scope)` checks it against a scope without computing any value, and returns its dimension.
`Expr.evaluate(scope)` returns a `Quantity`, and `Expr.test(scope)` returns the truth of a condition. Both run
`check` first. `Expr.names` lists the names it reads.

Grammar, loosest binding first:

```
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
```

- `^` is right-associative and binds tighter than unary minus: `-2 ^ 2` is `-4`.
- Comparisons do not chain: write `a < b and b < c`.
- `if`, `and` and `or` are lazy: an untaken branch, or the right operand that the left one makes unnecessary, is
  not evaluated. It is still checked: see the static check below.
- A string appears only as a table key, as in `rates["A"]`. A table is a mapping of names to quantities in the
  scope. A missing entry is an error.
- The only names are the names in the scope. There are no attributes, no loops, and no calls outside the list
  below. Unknown names, unknown functions and attribute access are refused.
- A number directly after `%` or `‰` is refused: `5 % 2` is five per cent followed by a stray 2, and there is no
  modulus operator. Write `5 % * 2` for five per cent of two.
- A unit follows its number, with or without a space. `2 m /s` is `2 m` divided by the name `s`, which is only
  meaningful when `s` is in scope; `2 m/s` is a speed. `10 m/s^2` is an acceleration.

### The static dimension check

`check` walks every node, in every branch of every `if`, before any value is computed. It refuses:

- a name, or a table entry, that is not in the scope, in any branch;
- an `if` whose branches differ in dimension, whatever the condition;
- the operands of `+`, `-`, every comparison, `min`, `max`, `clamp`, `lerp`, `atan2` and `round` (with a step)
  that differ in dimension;
- `and` and `or` operands that are not both conditions;
- a trigonometric argument that is not dimensionless, and a bare number used as an angle;
- the exponent of a dimensioned base that is not a whole number, or is beyond 16 in magnitude.

The exponent of a dimensioned base is evaluated during the check, so it must be a number or a name with a
value. A failing exponent is refused even in an untaken branch. Division by zero, `sqrt` of a negative number and
`atan2(0, 0)` are not checked statically: they are values, and they are raised only when that branch runs. The
check is not cached: the tree has at most 1 000 nodes.

Functions, with their arity:

| Function | Arguments | Result |
|---|---|---|
| `min`, `max` | one or more, equal dimensions | the least or the greatest |
| `abs` | 1 | the absolute value |
| `sqrt` | 1 | the root; the dimension exponents are halved |
| `sin`, `cos`, `tan` | 1, dimensionless (`30 deg` or `0.52 rad`, never `30`) | a dimensionless value |
| `atan2` | 2, equal dimensions, not both zero | an angle in radians, dimensionless |
| `round` | 1 or 2 | the nearest integer of the value, or the nearest multiple of a positive step; halves round away from zero |
| `clamp` | 3, equal dimensions, lower ≤ upper | the value between the bounds |
| `lerp` | 3: two of equal dimensions, a dimensionless weight | `a + (b − a) · t` |

Operands of `+` and `-`, of every comparison, and of every function above, must have equal dimensions. A
dimensioned quantity takes only a whole power, of at most 16 in magnitude.

### Comparisons and rounding

`==`, `!=`, `<=`, `>=`, `<` and `>` compare with a relative tolerance of 1e-12 of the larger magnitude, with an
absolute floor of 1e-12 for values at zero. So a value at a limit is at the limit: `700 mm <= 0.7 m` holds, and
`700 mm < 0.7 m` does not. `round` rounds half away from zero on the decimal digits of its inputs (their shortest
`repr`), so `round(1150 mm, 100 mm)` is `1.2 m`, and `round(0.49999999999999994)` is `0`.

## Units

Each literal number takes an optional unit. Every value is stored in SI. Each unit's factor is an exact ratio,
and a decimal factor is applied by division: `700 mm` is `700 / 1000` metres, which is exactly `0.7`.

| Dimension | Units (SI factor) |
|---|---|
| length | `mm` (1/1000), `cm` (1/100), `m`, `km` (1000) |
| angle, dimensionless | `rad` (1), `deg` (π/180), `gon` (π/200) |
| time | `s`, `min` (60), `h` (3600) |
| speed | `m/s`, `km/h` (5/18) |
| acceleration | `m/s^2`, `m/s²` |
| mass | `g` (1/1000), `kg`, `t` (1000) |
| force | `N`, `kN` (1000) |
| ratio, dimensionless | `%` (1/100), `‰` (1/1000), `1:n` (1/n) |

`1:n` is a ratio, written with a literal number `n`, and its left side is `1`. A dimension prints as, for example,
`L T^-1`; an angle has no dimension of its own, so `300 m * 0.5 rad` is `150 m`.

`to_unit(value, unit)` returns the number of units, rounded to 15 significant digits, so a value converted back to
the unit it came from is exact: `to_unit(7 cm, cm)` is `7`.

## Caps and errors

| Cap | Value | Error |
|---|---|---|
| expression nodes | 1 000 | `ExpressionSyntaxError` at the node that goes over |
| expression depth | 32 levels of the syntax tree, and 32 nested parentheses, calls or unary signs | `ExpressionSyntaxError` |
| file size | 1 MiB of UTF-8 | `DefinitionError` at 1:1 |
| file lines | 25 000 | `DefinitionError` at the first line over |
| file nesting | 32 levels | `DefinitionError` at the opening bracket |
| file nodes | 25 000 | `DefinitionError` at the node that goes over |

Errors:

- `DefinitionError(source, line, column, message)` for a file, a form's change, or a schema check. `line` and
  `column` are 1-based, and 1:1 when no position is known. A quoted piece of the input is cut to 80 characters and
  followed by `…`, and a whole message to 200 characters.
- `ExpressionError(message, offset)` for an expression. `offset` is the 0-based character offset of the node at
  fault. Three subclasses: `ExpressionSyntaxError` (the grammar, a cap, a condition used as a value, a percent
  before a number), `ExpressionDimensionError` (operands of different dimensions, or a trigonometric argument that is
  not dimensionless) and `ExpressionEvaluationError` (a division by zero, an unknown name, a missing table entry, a
  result that is not finite, or an angle of zero and zero).
- `UnitError`, and its subclass `DimensionError`, for the units module.

A syntax tree of 32 levels is a sum of 32 terms: `a + b + c` nests one level per `+`. A longer sum is refused, and
the message names the cap.

## Examples

```
1500 mm                       -> 1.5 m
700 mm == 0.7 m               -> true (exactly)
3.5 %                         -> 0.035
1:12                          -> 0.0833…
45 deg                        -> 0.785… (dimensionless, radians)
sin(30 deg)                   -> 0.49999999999999994 (the binary result, within the comparison tolerance of 0.5)
sin(30)                       -> refused: write 30 deg or 0.52 rad
2 ^ 3 ^ 2                     -> 512
300 m * 0.5 rad               -> 150 m
round(1150 mm, 100 mm)        -> 1.2 m
if span > 2 m then 1 else 2   -> 1   (span = 3 m)
if x > 1 then 1 m else 2 kg   -> refused for every x: the branches differ in dimension
1 m + 1 s                     -> ExpressionDimensionError at offset 4
1 / 0                         -> ExpressionEvaluationError at offset 2
5 % 2                         -> ExpressionSyntaxError at offset 4
```

## Writing a definition with its schema

Tests and the example schema show the whole path: `load` the text, `Schema.validate` the definition, `set` a value
the form has changed, and `dump` the text back.
