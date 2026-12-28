# T-335 — Drainage checks and clashes against the rules (backend, client)

**Milestone:** Phase 4, checks. **Depends on:** T-330, T-331. **ADR:** 0021, 0030, 0033 §8. **Closes:** F585, F586, F589. **Estimate:** M, one worker.

## Context

**What the user gets:** the issue list says where a pipe is too flat or too shallow, where a manhole is missing, and where a pipe meets a cable, a mast or a bridge's foundation, each with the limit and its source.

## Preconditions

`checks/cables.py` and `cables/checks.py` as the pattern (the strictest active pack counts); `checks/objects.py` for solids; `checks/earthworks.py` for `drainage.gradient`.

## Deliverables

`coypu_design/drainage/checks.py`, `drainage/clash.py`, `checks/drainage.py`, `checks/earthworks.py` (contract 3), `rules/schema.py`; the example packs; `check_labels.py` and the client's `limit_names.gd`;
`rules-and-checks.md`, `drainage.md`; chapter 17 and the drainage chapter (en, cs); tests.

## Contract

1. **Limits**, all optional, so a pack without them gives what it gave:

   | Limit | Unit | Check |
   |---|---|---|
   | `drainage.ditch_gradient.min`, `drainage.drain_gradient.min`, `drainage.pipe_gradient.min`, `drainage.pipe_gradient.max` | ‰ | `drainage.gradient_low`, `drainage.gradient_high`, by link |
   | `drainage.cover.min`, `drainage.under_track_cover.min` | m | `drainage.shallow`: above the crown; under a track from the sleepers' underside |
   | `drainage.ditch_below_formation.min` | m | `drainage.ditch_high`: the ditch's bottom below the formation's edge |
   | `drainage.manhole_distance.max` | m | `drainage.manhole_distance`: along drains and pipes between two manholes, chambers or ends |
   | `drainage.track_distance.min` | m | `drainage.near_track`: the trench's edge from the axis |
   | `drainage.clear_cable.min`, `drainage.clear_pipe.min`, `drainage.clear_foundation.min`, `drainage.clear_structure.min` | m | `drainage.clash`: the clear distance in space |

2. **Clashes.** A pipe is a round body of its outer diameter along its line, a trench or a manhole its outer shape. The distance to a cable is that to its line with the pipe or trough around it; to an object that stands on a foundation
   (the role rule of `cables.md`), to its solid below the ground, else its box; to a structure, to the bodies of its layout. A pair closer than the limit is one issue with the place, the value and both ids. A pair that touches is an issue without any limit.
   Left out: links that share a node, a culvert with its own link, a pipe that enters a structure at a node named for it. Search by a grid, never all pairs.
3. **The old check told right.** `drainage.gradient` reads the fill's toe ditch too (F586): a side in fill without one still drains over its slope. A low point is an issue where the ditch rises both ways and the network has no inlet, link or outfall there
   (F585, `drainage.closed_low_point`, a warning, because a project may hold its outlets elsewhere). Where a ditch is in the network, the network's checks speak for it and the old one is silent, so nothing is said twice.
4. **Severity** follows the source (ADR 0021): a typical limit gives a warning. A limit without a pack is `not_checked`. The checks run in `drainage.list` and in `checks.run`, with the same results, and a click leads to the element.

## Invariants

Checks are pure functions. The example packs hold round made-up values. No Czech value is added here (that needs the documents, see T-338's note). A project without drainage keeps its issues except by contract 3, each change listed.

## Acceptance criteria

1. Each check fires at its limit less 1 mm (or 0.01 ‰) and is silent at the limit.
2. Distances between two skew lines, a line and a box, a manhole and a trough against closed formulas, within 1 mm; the pairs left out are tested.
3. 500 links, 500 cables and 2 000 objects: at most 1 s.
4. Scenario 1 and 2 before and after contract 3 in one table. A new warning there is right or the rule is wrong; say which.
5. The report (XLSX, PDF), the issue list and BCF show the new rows, en and cs.

## Out of scope

Capacity, fill and velocity (T-336). Moving a pipe out of a clash.

## Verification

The check, rule-pack, report, cable and earthworks tests, both scenarios, the gates of README.

## Report back

The table of criterion 4; the pairs a user may want left out as well.
