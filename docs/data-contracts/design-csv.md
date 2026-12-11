# Design CSV: the PIs and the VPIs of an alignment design

T-176. Two plain CSV files carry the editable parts of an alignment design (ADR 0015): one file of PIs (the
plan) and one file of VPIs (the profile). `design.import_csv` reads them, `design.export_csv` writes them
(`docs/protocol/ipc.md`). The reader and writer are `coypu_io_landxml/design_csv.py`. ADR 0012 assigns no
package to tabular formats, so the module sits in `io-landxml`, beside the other exchange format of a
design.

The file conventions follow the CSV contracts the backend already reads (`coypu-kinematics.md`): one
header line of column names, one record per line, numbers as raw floats in SI units with `.` as the
decimal mark. A design CSV adds comment lines, a `;` dialect, identifiers and refusals by line.

## Encoding and lines

- UTF-8, with or without a byte-order mark. Any other encoding is refused at the first line that does not
  decode.
- LF or CRLF line ends are read. The writer writes LF.
- A line that is empty or starts with `#` (after leading blanks) is a comment.
- A comment line before the header may carry options as `key=value` words. Options after the header are
  refused.

| Option | Values | Default |
|---|---|---|
| `decimal` | `.` or `,` | `.` |
| `order` | `EN` or `NE` | the project CRS's own axis order; `EN` without a CRS |
| `sign` | `auto`, `positive` or `negative` (Křovák only) | `auto` |

Example: `# decimal=, order=NE`.

## Separator and decimal mark

The separator is detected from the header line: `;` when the header holds one, `,` otherwise. A `,` decimal
mark is allowed only with `;` separators, and only when the file declares it with `# decimal=,`. A number
with the other decimal mark is refused. Cells may be quoted as in RFC 4180.

## The PI file

```
id,e,n,radius,l_in,l_out,kind_in,kind_out,cant_mm
```

Only `e` and `n` are required; the other columns may be left out of the header or left empty in a line.
Column names are case-insensitive. The lines are the PIs in order: the first line is the start point, the
last the end point, and the lines between are the PIs.

| Column | Meaning |
|---|---|
| `id` | a name for the line; unique in the file when given |
| `e`, `n` | the two coordinate tokens (see below), metres |
| `radius` | the curve radius, metres, > 0; empty on the start and end points |
| `l_in`, `l_out` | the entry and exit transition lengths, metres, ≥ 0 |
| `kind_in`, `kind_out` | `none`, `clothoid`, `bloss` or `cubic_parabola` |
| `cant_mm` | the curve's cant, mm, ≥ 0 (a magnitude towards the inside of the curve, F98) |

The start and end points carry no curve: a radius, a non-zero length, a cant or a transition kind on either
is refused.

### Missing values

A value left empty is taken, in this order, from:

1. the design being replaced (`design.import_csv` with `design_id`): the inner PI at the same index, when it
   is an inner PI there too;
2. the project's template (`template/1`, ADR 0016 §5): its default radius, its transition kind and its
   transition length rule evaluated at the PI's radius;
3. nothing: a PI without a radius is an angle point, and a transition without a kind is `none`.

A transition length left empty is the replaced PI's length when its kind is the same, then the template's
rule at the PI's radius, else 0. A cant left empty keeps the replaced design's cant of that PI when the number
of PIs is unchanged; a template gives no cant. When the number of PIs is unchanged, the existing design's PI
locks and its explicit cant ramps are kept; otherwise they are dropped.

### Coordinates

`e` and `n` are tokens, as `CLAUDE.md` and `dialects.resolve_coordinates` define them for every format:

- *Order* says which column holds the east-axis value. `EN` means `e` holds the east-axis value and `n` the
  north-axis value; `NE` swaps them. The default is the project CRS's own axis order: EPSG:5514 is `EN`,
  EPSG:5513 and EPSG:2065 are `NE`.
- *Sign* applies only to a Křovák CRS. With `auto`, values that are all positive (Y westing, X southing)
  become `E = −Y`, `N = −X`, and negative values are E, N already. `positive` and `negative` force the rule.
  `sign=positive` with any other CRS is refused.

So a Křovák file with positive values and one with negative values read to the same (E, N).

## The VPI file

```
id,station,height,radius[,kind]
```

`station` (absolute metres, the stations of the domain) and `height` (metres) are required. `radius` is the
vertical curve radius in metres, empty on the first and last VPI. A missing inner radius takes the replaced
design's value at the same index, then the template's vertical radius. The optional `kind` column is the
exchange label of a vertical curve, `circular` or `parabolic`; the writer adds it only when a VPI is labelled
`parabolic`, and a VPI without it keeps the replaced design's label, or is `circular`.

## Refusals

Every refused line is reported as `file:line: message`, with the file's name (not its folder) and the
1-based line number, in line order. A file with any refused line gives no rows, and the design does not
change. The backend's message lists the first 50 refused lines and then `and N more refused lines`.

Refused, among others: a cell that is not a finite number, a duplicate `id`, a radius or a curve on an end
point, an unknown transition kind, a negative cant, a negative length, a non-positive radius, a line with
more or fewer fields than the header, an unknown or repeated column, a missing `e`, `n`, `station` or
`height` column, fewer than two data lines.

A file over 10 MiB or over 100 000 lines is refused before it is parsed, within a second.

## Writing

`design.export_csv` writes:

```
# COYPU Builder design CSV: PIs
# order=EN sign=negative
id,e,n,radius,l_in,l_out,kind_in,kind_out,cant_mm
PI0,-743210.123456789,-1043567.987654321,,,,,,
PI1,…
```

- `,` separators, `.` decimals, LF line ends, UTF-8 without a byte-order mark.
- Every number is Python's `repr` of the float64 value: the shortest text that reads back to the same
  float, so reading the files back gives an equal design, field by field.
- The PI file's second line records the order, and for a Křovák CRS `sign=negative`, so the file reads
  back without knowing the project.
- The ids are `PI0`, `PI1`, … and `VPI0`, `VPI1`, …
- A CSV cannot hold a PI's locks or a curve's explicit cant ramps: the export says so in its warnings.
