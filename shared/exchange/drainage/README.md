# The drainage exchange: `coypu/drainage_request/1` and `coypu/drainage_result/1`

COYPU Builder lays out drainage and computes no flow. A program that does, such as COYPU Designer, reads a
**request** and writes a **result** (ADR 0033 §5 to §7). This folder is the contract between them:

| File | What it is |
|---|---|
| `request_1.schema.json`, `result_1.schema.json` | the shape of the two files, JSON Schema 2020-12 |
| `examples/<name>.request.json`, `.result.json` | five worked pairs, made by `tools/make_drainage_exchange.py` |
| this file | what the members mean, and what a schema cannot say |

A repository that builds against these files copies them and pins each by the SHA-256 of its bytes. The files are
UTF-8 without a byte order mark, with LF line ends.

## Rules for both files

- **Units** are metres, square metres, cubic metres and seconds, except where a name says otherwise
  (`duration_min`, `emptying_h`). Levels are heights in `height_system`. `e` and `n` are east and north in `crs`,
  never west and south.
- **Numbers are finite.** `NaN` and `Infinity` are refused, although some JSON readers take them. A reader takes
  `5` and `5.0` alike.
- **Unknown members are ignored**, so a member can be added without a new version. A change of meaning, or a new
  required member, is a new major version. A reader refuses a `schema` it does not know.
- **Ids are opaque text.** Give them back as they came. They are random and name no person.
- **Text is text.** Nothing in a file is run, opened or followed.
- A result file holds at most 32 MiB. Builder cuts a text at 500 characters.

## The request

| Member | Meaning |
|---|---|
| `app` | the program that wrote the file |
| `project` | `id` and `variant_id` name the project and its variant for good; keep them with the calculation. `name` and `variant` are for the reader and may change |
| `request_id` | a new id for every export |
| `crs`, `height_system` | names such as `EPSG:5514`; `""` for local coordinates or an unnamed height system |
| `language` | the language for messages, `en` or `cs` today |
| `case` | the user's calculation case, below |
| `limits` | the limits of the project's rule packs by name, with unit (`""` is a plain ratio) and source. A name you do not know is ignored |
| `proposals_from` | the parts a proposal may name, below. `part` is the SHA-256 of the part's definition, and is all that a proposal gives back |
| `systems` | the networks, each with its outlet, an outfall or a soakaway |

The limits that a result is checked against are `drainage.fill.max` (a ratio), `drainage.velocity.min` and
`drainage.velocity.max` (m/s). Each may be absent. Builder makes these checks itself; a calculation needs the limits
only for its messages and proposals.

The systems of a file share no node and no link. Builder leaves out a system that is unfit to be calculated and
tells the user why.

### Nodes

`kind` is `manhole`, `inlet`, `soakaway`, `outfall`, or `joint`, where nothing is built. `invert` is the level of
the inside bottom. `top` is the level of the rim or the ground, above which water spills. `part` is `""` for a
joint. `parameters` holds the part's plain numbers in SI units.

**A soakaway** has `length_m`, `width_m`, `depth_m` and `porosity` (0 to 1). Its `invert` is its bottom; the links
enter higher.

### Parts

`parameters` of a node and of an entry in `proposals_from` have these names by the part's `form`. Those in brackets may be
absent. A node's form is its kind; a manhole or an inlet is round or rectangular.

| `form` | Parameters | As a link's `profile` |
|---|---|---|
| `ditch` | `bottom_width_m`, `depth_m`, `slope_left`, `slope_right`, [`lining_m`] | `trapezoid`, the same names |
| `channel` | `inner_width_m`, `inner_depth_m`, `wall_m`, `base_m`, [`cover_m`] | `rectangle`: `width_m`, `height_m` |
| `pipe`, `drain` | `inner_diameter_m`, `wall_m`, `trench_width_m`, `bed_m`, `surround_m`; `drain` also [`filter_top_m`] | `circle`: `diameter_m` |
| `manhole`, `inlet` | `inner_diameter_m`, or `inner_width_m` and `inner_length_m`; `wall_m`, `base_m`, `sump_m`, `cover_m` | |
| `soakaway` | `length_m`, `width_m`, `depth_m`, `porosity` | |
| `outfall` | [`headwall_width_m`, `headwall_height_m`, `headwall_thickness_m`], all or none | |

### Links

- `from` and `to` are the direction the designer means. A link without a fall, or with a rise, can occur: say so in
  a message and set the system to `failed` if your method cannot take it.
- `invert_from` and `invert_to` are the levels of the link's own two ends. They may lie above the node's `invert`.
- `length_m` is the length in plan along the link's course, which can be longer than the distance of its nodes.
- `material` is a key of the case's `roughness`. A material that the case does not name is an error to report.
- `inflow_per_m` is true where the case's `drain_inflow_l_s_m` enters along the link.

| `profile.shape` | Members |
|---|---|
| `circle` | `diameter_m` |
| `rectangle` | `width_m`, `height_m` |
| `trapezoid` | `bottom_width_m`, `depth_m`, `slope_left`, `slope_right`: run over rise, 1.5 for 1 : 1.5 |

All are inside dimensions. A `pipe`, a `drain` and a `culvert` are closed all round. A `ditch`, a `section_ditch`
and a `channel` are open above.

**A ditch in pieces.** A `section_ditch` belongs to the cross-section of the track, and its profile or its fall can
change on the way. It is then written as several links, `<id>#1`, `<id>#2` and so on in the direction of flow.
Between piece *k* and the next stands a node of the kind `joint` with the id `<id>@<k>`; the first piece begins and
the last one ends at the link's own nodes. So every link has two nodes of the
file, and a calculation needs no special case. The result uses the same ids.

### Areas

An area is ground of one `class` that drains to one `receiver`, a node or a link of the file, but never a joint
between two pieces of a ditch.

- `path_m` and `drop_m` are the longest way of the water to the receiver and its fall on that way.
- `cut_off` is true where the area reaches the edge of the ground that is known. Its true size is not known, so
  tell the user.
- `side` (`L`, `R` or `""`), `s_from` and `s_to` (stations in metres, or null) say where it lies along the track.
- An area carries its class and no coefficient. The case gives the coefficient.

### The case

`case.text` is the user's definition file `coypu/drainage_case/1`, unchanged, and `case.sha256` the SHA-256 of its
UTF-8 bytes. It is YAML 1.2 without anchors, tags or merge keys. Its loader and schema come with T-334.

| Key | Meaning |
|---|---|
| `schema`, `name`, `title` | `coypu/drainage_case/1`, a short name, a title |
| `method` | the method's name. `rational` is the only one named so far |
| `settings` | names with a number or a text, for the method |
| `return_period_years` | of the rainfall below |
| `rainfall` | rows of `duration_min`, rising, and `intensity_l_s_ha` in litres a second and hectare |
| `runoff` | the coefficient of each class, 0 to 1 |
| `roughness` | Manning's *n* of each material, in s/m^(1/3) |
| `entry_time_min` | the least time of entry |
| `drain_inflow_l_s_m` | what enters a drain, in litres a second and metre |
| `sources` | where the values come from. Show it beside the results |

The setting `infiltration_m_s`, the rate at which water leaves through a soakaway's bottom, is read by the
examples. Ask for a value that is missing; do not assume one.

## The token

A token is the fingerprint of all that can change the numbers of one system. **Copy it into the result and never
compute it.** Builder compares it with the token of the design as it is now, and a difference marks the system's
results as out of date.

For whoever writes a request, the token is the SHA-256, in lower-case hexadecimal, of the UTF-8 bytes of this
object:

    {"areas": [...], "case": <case.sha256>, "limits": {<name>: {"unit", "value"}}, "links": [...], "nodes": [...]}

1. `nodes` and `links` are those the system names, sorted by `id`, without `name`, and nodes without `part`. A
   part's hash also covers its title, and all that counts of a part is in `parameters`.
2. `areas` are those whose receiver is one of these, each with all its members, sorted by their own text of step 4.
3. Every number becomes a float, rounded half to even to 0.01 for `area_m2`; to 0.001 for coordinates, levels,
   stations and every member whose name ends in `_m`; to 0.000001 for any other. A negative zero becomes zero.
4. The text is JSON with sorted keys, without spaces, with letters beyond ASCII as they are and with each float as
   its shortest text that reads back the same, `5.0` for five (Python: `json.dumps(value, sort_keys=True,
   separators=(",", ":"), ensure_ascii=False)`).

A request carries its numbers already rounded in this way, so a calculation sees what the token covers.

## The result

| Member | Meaning |
|---|---|
| `app`, `method` | the program, and the method with the settings really used |
| `created` | the time in UTC, as `2026-12-26T12:00:00Z` |
| `request_id`, `project` | copied from the request. Builder refuses the result of another project or variant |
| `calculation` | your own file: an `id` that stays the same for the life of that file, its `name`, `file_name` without a folder, and `file_sha256` |
| `systems` | one entry for each system of the request: its `token`, `done` or `failed`, and its messages |
| `messages` | what concerns the whole run |

**The link between a project and its calculation** rests on two members. `calculation.id` tells Builder which of
the project's calculations was run. `calculation.file_sha256` is the hash of your file as saved with this result,
so that Builder can say later that the file has changed since. Save first, then hash, then write the result.
Without a saved file the hash is null and `file_name` is `""`. The `id` is then still wanted: keep one for as long as
the calculation is open and when it is saved later. A new one for every run would make a new calculation in the
project each time.

**A failed system** has no rows in `links` and `nodes`, and a message of the level `error` says why. A system that
is `done` has one row for each of its links.

No id occurs twice in `links` or twice in `nodes`, and each is an id of the request. Otherwise Builder refuses the
whole file and changes nothing.

| Of a link | Meaning |
|---|---|
| `flow_m3_s` | the flow that comes to the link, even if it cannot carry it |
| `capacity_m3_s` | what the profile carries when just full, without pressure |
| `velocity_m_s` | the velocity of the water that really passes |
| `depth_m`, `fill` | the depth of the water, and that depth over the inside height of the profile |
| `full` | true where the water fills the profile; `fill` is then 1 |
| `duration_min` | the duration of the rain that decides the flow; 0 where no rain does |

| Of a node | Meaning; leave out what does not apply |
|---|---|
| `water_level` | the highest level of the water |
| `spilled_m3` | what leaves the network there |
| `storage_m3` | the most water a soakaway holds during the rain, not the room it has |
| `emptying_h` | the time in which that water runs away |

A **message** has a `level`, the `ids` it is about (or none) and a `text` in the request's language.

A **proposal** names a link or a node, a `part` of `proposals_from` whose `form` is the kind of that link or node, `parameters` that replace some of the part's
(or `{}`), and a `reason`. A ditch of the cross-section and a culvert have no part of the list, so none is made for
them; write a message. Builder changes nothing until the user takes a proposal.

## The examples

All places, rainfall and coefficients are made up. They fit no place and no authority.

| Name | What it shows |
|---|---|
| `one_pipe` | one paved area, one pipe |
| `three_pipes` | two pipes that meet in a third, with areas of different time of flow; names in Czech |
| `ditch_culvert` | a ditch in two pieces into a culvert; an area that is cut off |
| `soakaway` | a drain with its own inflow, and a soakaway |
| `overloaded_pipe` | a pipe under pressure, water that spills, a proposal |

`file_sha256` is null in all of them, for no program has saved a file. The hashes in `part` belong to no real
definition.

### How the examples are computed

This is a simple method, chosen because it can be followed by hand. **Your program need not use it.** One that does
should agree within 0.5 %.

1. **Time of entry** of an area: `t = 0.0195 · L^0.77 · S^−0.385` minutes (Kirpich) with `L = path_m` and `S =
   drop_m / path_m`, at least 0.001; never less than the case's `entry_time_min`, which also holds for `L = 0`.
2. **Time at a link**: the longest of the case's `entry_time_min`, the times of entry of the areas of its upper
   node and of the link itself, and for each link above, that link's time and the time its water takes through it
   (`length_m / velocity`).
3. **Rain** of that duration: linear between two rows of the table, and the first or last row's beyond its ends. 1
   l/s/ha is 10⁻⁷ m/s.
4. **Flow**: `Q = i · Σ(area · coefficient) + Σ(drain inflow)` over everything above and the link itself. An area
   that drains along a link counts in full. A link never has less flow than one above it; if one above has more,
   its flow and its `duration_min` are taken.
5. **Capacity**, with `S` the fall over the length: `Q = A · (A/P)^(2/3) · √S / n` for the whole profile. A closed
   rectangle is wetted along its top too.
6. **Depth**: the smallest at which the same formula gives `Q`. In a circle the flow passes the full one at 0.82 of
   the diameter, so there is one such depth. The velocity is `Q / A`.
7. **Overloaded** (`Q` at least the capacity `Qf`): the pipe is full. At its lower end the water stands at the
   crown, `z = invert_to + height`. At its upper end it stands at `z + S · length · (Q/Qf)²`.
   - Is that above the node's `top`, the water stands at `top` and only `Qp = Qf · √((top − z) / (S · length))`
     passes.
   - The rest spills. The flow is taken to rise and fall evenly, each over the duration `d` of the rain, so the
     volume is `d · (Q − Qp)² / Q`.
8. **Water level of a node**: the highest of its links' ends, each invert plus depth, or the levels of step 7 for an
   overloaded pipe. Backwater is not followed.
9. **Soakaway**, with all areas and drains of the system: for each row of the rainfall table, `V = (i · Σ(area · coefficient) + Σ(drain inflow) − k · length
   · width) · duration` with `k = infiltration_m_s`. The greatest `V` is stored, at most `length · width · depth ·
   porosity`; the rest spills. The water stands `V / (length · width · porosity)` above the bottom, and empties in
   `V / (k · length · width)` with no more inflow.

10. **Proposal** for an overloaded link: of the parts whose form is the link's kind, the smallest that carries `Q` at the
    link's fall with a fill of at most `drainage.fill.max`.

**One pipe by hand.** 1000 m² paved at 0.9 are 900 m². The way of 40 m with a fall of 0.8 m takes 1.5 minutes, so
the least 5 minutes hold, with 300 l/s/ha: `Q = 3·10⁻⁵ · 900 = 0.027 m³/s`. The pipe has `A = 0.0707 m²`, `A/P =
0.075 m`, `S = 0.01` and `n = 0.013`, so `Qf = 0.0967 m³/s`. A depth of 0.108 m carries 0.027 m³/s: a fill of 0.36
at 1.17 m/s.

**The overloaded pipe by hand.** `Q = 0.0405`, `Qf = 0.01523 m³/s`, `z = 99.75`. The pressure would lift the water
to `99.75 + 0.4 · 2.659² = 102.58`, above the rim at 101.20. So `Qp = 0.01523 · √(1.45 / 0.4) = 0.0290 m³/s`
passes, at 1.64 m/s, and `300 · 0.0115² / 0.0405 = 0.98 m³` spill.

## What the examples do not cover

A failed system, several systems in one file, a saved calculation file, open channels that overflow, networks where
water divides, a soakaway that spills, a way of no length or no fall, and backwater. The contract allows all of them.
