# T-338 — Drainage laid out by rule (backend, client)

**Milestone:** Phase 4, assets and systems. **Depends on:** T-331, T-335. **ADR:** 0033, 0031 §5 (a rule that makes entities, not a generator). **Estimate:** M, one worker.

## Context

Drawing forty manholes by hand is slow. **What the user gets:** a stretch of track, a side and a part give a trackbed drain or a collector with manholes at the allowed distance, graded, joined to the ditches and led to an outfall; the rest is changed by hand.

## Preconditions

`drainage.add_path`, `insert_node`, `grade` and the limits of the packs.

## Deliverables

`coypu_design/drainage/rules.py`; the commands and previews; the dialogs; `drainage.md`; the drainage chapter (en, cs); tests.

## Contract

1. **`drainage.lay_along`** `{alignment_id, s_from, s_to, side, offset?, link_part, node_part, spacing_m?, depth_m?, gradient_permille?, outlet_id?}`: nodes from the outlet's side at equal distances of at most `spacing_m` (default: the packs' `drainage.manhole_distance.max`), also at each end, at a kink of the
   axis and at a change of the direction of fall; links `straight` for pipes; graded by T-331's `least`. Without a direction the fall follows the track. The default offset lies outside the ballast, clear of masts and cables by the packs' limits, and one offset holds for the whole stretch; where none is clear, the nearest is taken and the clash is named.
2. **`drainage.connect`** `{from_ids, to_link_ids|to_node_ids, link_part, node_part?}`: joins ditches' low points, inlets and drains to the nearest place of a collector downstream, with a manhole there when there is none, crossing a track square to it.
3. **`drainage.inlets_at_low_points`** `{alignment_id, side?, node_part}`: an inlet or outfall at each closed low point.
4. Each is one undo step with a preview, makes ordinary nodes and links, leaves out what is joined already, and answers with what it could not do and why. Nothing is run again by itself.
5. **Client.** *Lay along…* and *Connect…* with the ghost, the count and the issues the result would have.

## Invariants

The rules use the commands' own functions, so a hand-made and a rule-made network are the same kind of thing. Limits come from packs; a value no pack gives is asked for, not invented.

## Acceptance criteria

1. On a line with a crest, a sag, a curve of R 300 m and a station: no manhole farther than the limit, falls at or above the least, no issue of T-330 or T-335 that the reply does not name.
2. Run again, each rule adds nothing. Undo leaves the document byte-identical.
3. With masts and a cable trench in the way, the chosen offset is clear, or the clash is named.
4. A capture `drainage_rule_1280` (en, cs).

## Out of scope

Sizing. A Czech pack of parts and limits: its values must be read from the documents in force, which the user has, and it goes into `cz_rail` with its sources by ADR 0030 as a task of its own.

## Verification

The drainage, check and rule tests, scenario 1, the gates of README, the client's tests.

## Report back

How much of scenario 1's drainage the three rules lay without a hand, and what is left.
