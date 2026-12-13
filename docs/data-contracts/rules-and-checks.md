# Rules and checks: rule packs, issues and the check run

T-189, ADR 0021. A **rule pack** names the limits a design must meet: minimum radius, maximum cant, maximum
gradient, track spacing and the rest, per mode and per speed band. The **check engine** measures each design
against the active pack of its mode and reports **issues**. Live checks run inside every design command; the
full run is a job (`checks.run`). The methods are in `docs/protocol/ipc.md`.

The code: `coypu_design/rules` (the pack format), `coypu_design/checks` (the engine and the checks, pure),
`coypu_server/check_view.py` (the session's view of the document, the packs, the wire shapes) and
`coypu_server/rule_checks.py` (the methods).

## Rule packs: `coypu/rules/1`

A pack is a YAML file in the definition language (`definition-language.md`): the same size caps, no anchors,
aliases or tags, and every refusal names its line and column. Its schema is
`coypu_design/rules/rules_1.schema.json`.

```yaml
schema: coypu/rules/1
name: my line
description: optional text
modes: [heavy_rail]
common:                      # limits every band shares
  cant.max: 150 mm
  vertical_radius.min: 2000 m
  x_min_speed_kmh: 40 km/h   # an extension: kept, never checked against the limit names
bands:                       # ascending; a speed belongs to the first band whose v_max_kmh it does not pass
  - v_max_kmh: 80
    limits:
      radius.min: 250 m
      cant_deficiency.max: 130 mm
  - v_max_kmh: 160
    limits:
      radius.min: 1000 m
      element_length.min_curve: max(20 m, 1 s * V)   # V is the band's v_max
gauges: {}                   # named point lists, kept for the clearance checks
```

- **Values carry units** and are expressions: `250 m`, `2 ‰`, `1:400`, `limits["radius.min"] / 10`,
  `1 s * V`. A value of the wrong dimension, a bare number, a negative value or a cycle of `limits[...]`
  references is refused at its line.
- **Limit names** are a closed list (`coypu_design/rules/schema.py: LIMITS`). An unknown name is refused at its
  key; a name starting `x_` is an extension, kept and offered to the checks that read it.
- **Bands** must be strictly ascending by `v_max_kmh`. `limit(name, mode, speed)` takes the band's value, then
  the common value; above the top band only the common value applies; for a mode the pack does not list the
  answer is "no limit".
- **A missing limit is never a pass.** A check whose limit the pack does not define reports
  `not_checked: (check, limit)`, and no issue.
- **The hash** of a pack is the SHA-256 of its UTF-8 text. The document stores the text of every pack it uses
  (definition kind `rules`), and the active pack per mode (the `rules_setting` row) by hash.

| Limit | Unit | Read by |
|---|---|---|
| `radius.min` | m | `radius.min` |
| `cant.max` | mm | `cant.max` |
| `cant_deficiency.max` | mm | `cant_deficiency.max`, and the speed of a curve |
| `cant_excess.max` | mm | `cant_excess.max`, at the extension `x_min_speed_kmh` |
| `cant_ramp.max_gradient` | ‰ (mm of cant per m) | `cant_ramp.max_gradient` |
| `gradient.max` | ‰ | `gradient.max` |
| `vertical_radius.min` | m | `vertical_radius.min` |
| `element_length.min_curve` | m | `element_length.min_curve` |
| `element_length.min_straight` | m | `element_length.min_straight` |
| `track_spacing.min` | m | `track_spacing.min` |
| `track_spacing.max_search_m` | m | the pairing of `track_spacing.min` (default 10 m) |
| `cut_slope.max`, `drainage_gradient.min`, `clearance.min` | ratio, ‰, m | reserved for later checks |
| `catenary.stagger_m`, `catenary.max_offset_m`, `catenary.max_span_m`, `catenary.min_span_m` | m | the catenary and trolleybus layout rules (T-197, `systems.md`) |
| `platform.edge_offset_m`, `platform.height_above_rail_m` | m | the platform layout rule (T-197) |
| `crossing.barrier_distance_m` | m | the level-crossing layout rule (T-197) |
| `signals.approach_distance_m` | m | the signal layout rule (T-197 Part B; not available yet) |

### The example packs

`coypu_design/rules/catalogue/` holds four example packs, one per mode family: heavy rail, tram, trolleybus
and service road. Their values are round and plausible. Each file opens with a comment saying it is an
example, not taken from any standard, and that the user's own pack governs. A project has **no active pack**
until the user picks one (`rules.set_active`) or imports their own (`rules.import`): with none, every check is
`not_checked`.

## Speed

The permitted speed of a curve is `V = sqrt(R · (D + I) / C)` in km/h, with `R` in m, the cant `D` and the cant
deficiency `I` in mm, and `C = 11.8` at a 1500 mm base (`C` scales with the base). It agrees with the shared
COYPU engine's `calculateSpeed` to 1e-12 relative.

A design without a line speed takes the speed of a curve from the pack: the fastest band whose
`cant_deficiency.max` permits a speed above the band before it, capped at that band's `v_max_kmh`. A straight
runs at the top band.

**The line speed (T-190).** A design may carry its own line speed, `line_speed_kmh`, set and cleared with
`design.set_line_speed` as one undoable command. It is stored in the design's row beside the design (the
`line_speed_kmh` member of the row's `data`, written only when there is one), so it changes neither the
geometry nor the design's content key, and `design.get` returns it. With a line speed every check of the design
reads it as the speed of each curve and straight: it chooses the band, and `cant_deficiency.max` measures
`C·V²/R − D` at it, so a curve too sharp for the line speed is an issue, which the speed the pack permits never
is. A value at or below 0, or above 400 km/h, is refused with the key `design.line_speed_refused` (args `value`
and `max`). The reply carries the live checks of the whole design. With no `cant_deficiency.max` the speed is unknown, and every band limit is
`not_checked` with the reason `cant_deficiency.max`. A check over a station range uses the arc's speed when
the range lies on one arc, and the straight speed otherwise.

## Checks

| Check | Family | Measures | Station range |
|---|---|---|---|
| `radius.min` | alignment | the arc radius | SC to CS |
| `cant.max` | alignment | the arc cant | SC to CS |
| `cant_deficiency.max` | alignment | `C·V²/R − D` at the curve speed | SC to CS |
| `cant_excess.max` | alignment | `D − C·V²/R` at `x_min_speed_kmh` | SC to CS |
| `cant_ramp.max_gradient` | alignment | `D/L` (linear), `1.5·D/L` (Bloss, its steepest) | the ramp |
| `gradient.max` | alignment | the tangent grade | between the vertical curves |
| `vertical_radius.min` | alignment | `2·half / |Δg|` | the vertical curve |
| `element_length.min_curve` | alignment | CS − SC | SC to CS |
| `element_length.min_straight` | alignment | the straight between two curves | ST to the next TS |
| `track_spacing.min` | clearance | the least distance to the partner track | one issue per run below the limit |

**Track spacing.** Two designs of one mode are a pair when one is derived from the other, or when their
boxes lie within `track_spacing.max_search_m`. The lower id of an underived pair, or the derived design, is
sampled every 5 m and at every key point of either design; each sample takes the perpendicular foot on the
other design and the limit of its own speed. A run of samples below the limit, less a 1 mm tolerance, is one
issue whose value is the least spacing and whose range runs between the last samples that met it.

## Issues

| Field | Meaning |
|---|---|
| `id` | the first 16 hex digits of SHA-256 over `[check, sorted objects, floor(s_from / 10 m)]` |
| `check`, `family`, `severity`, `key`, `args` | what was found; `key` is `check.<check>` and `args` fill its message |
| `objects` | the ids of the designs involved, sorted |
| `s_from`, `s_to` | the station range, in metres, on the design `args.design` |
| `value`, `limit`, `unit` | what was measured, against what |

The id stays the same while the issue stays in its 10 m bucket: an edit elsewhere, or a shift of less than the
bucket, keeps it, and with it the issue's note. When two issues of one check and objects start in one bucket,
the later ones in station order hash their bucket as `<bucket>#1`, `<bucket>#2`, so every id is unique. Every
issue is `error` today.

A **note** (`checks.note`) is an `issue_note` entity keyed by the issue id: up to 2000 characters of text and
an `accepted` flag. An empty, unaccepted note removes it. Notes are undoable and survive every rerun.

## When checks run

- **Live.** Each design command (`design.*`) checks the span it changed after the edit, plus the whole of any
  design it created, derived or detached, and returns `checks: {issues_in_span, not_checked}` in its reply.
  A span-local run gives exactly the issues of a full run that meet the span. A failure of a live check is
  logged and leaves the command's own reply intact.
- **Full.** `checks.run {job_id}` runs every check over the active designs in a worker thread, with
  `job.progress` per design. It is cancelled between designs and between chunks of spacing samples; a
  cancelled run records nothing. The result is cached by document revision: a second run at one revision is
  answered from the cache.
- **Reading.** `checks.issues` filters the last full run by mode, family, severity or object, and says `stale`
  when the document has changed since. After a run the server sends `checks.updated {revision,
  counts_by_severity}`.

Budgets: a live check of a 2 km span of Kralupy takes at most 30 ms (median); a full run over Kralupy and a
derived track at most 2 s; a cancel is answered within 0.5 s.
