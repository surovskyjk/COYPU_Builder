# T-332 — Drainage on sheets: plan, cross-section, longitudinal section, scheme and tables (backend, client)

**Milestone:** Phase 4, drawings. **Depends on:** T-330, T-331 (the longitudinal section). **ADR:** 0023, 0033 §9. **Estimate:** M to L, one worker.

## Context

**What the user gets:** the drainage drawings of a project: the plan with numbered manholes and arrows of flow, the longitudinal section with its bands,
an overview scheme, and tables of elements, all from the present design.

## Preconditions

The drafting views `cables.py`, `wiring.py`, `profile.py`, `bands.py` and `table.py`, and `drainage.long_section` (T-331).

## Deliverables

`coypu_drafting/views/drainage.py`, `drainage_profile.py`, `drainage_scheme.py`, `drainage_layout.py`, `views/table.py`, the neutral drawing styles, `drawing_sets` definitions;
`coypu_server/drainage_drawings.py`; `client/addons/coypu_sheets/` (a sheet made from a chain); `drawings.md`; chapter 25 and the drainage chapter (en, cs); tests.

## Contract

1. **Plan.** Layers `drainage.ditch`, `drainage.drain`, `drainage.pipe`, `drainage.node`, `drainage.label`. A pipe is a line at small scales and its true width from 1:200
   on; a manhole, inlet, soakaway and outfall a symbol of the style, or its true outline from 1:200 on. An arrow shows the direction of flow. Labels: a node's name with top and
   invert, a link's part, length and gradient. A section's ditch is drawn once.
2. **Cross-section.** The cut pipe, trench, bed and filter, manhole and channel with their hatches, and the level of a ditch's bottom.
3. **Viewport kind `drainage_profile`**: target `{link_ids}`, scales as the profile's (horizontal and vertical), content of `drainage.long_section`, bands chosen by the options
   `bands` from `distance`, `station`, `top`, `invert`, `depth`, `length`, `gradient`, `part`, `flow`, `fill`. The last two are empty until T-336. A chain longer than its frame is cut and reported
   (`drawing.drainage_cut`), as the wiring scheme does; the client offers the following sheets.
4. **Viewport kind `drainage_scheme`**: systems as trees, the outlet at one side, nodes in the order of their stations, branches in contiguous rows (the rule of ADR 0031 §7).
   An edit elsewhere leaves the layout as it was.
5. **Tables**: sources `drainage_nodes` (`number`, `name`, `type`, `track`, `station`, `offset`, `easting`, `northing`, `top`, `invert`, `depth`) and `drainage_links` (`number`, `name`, `type`, `from`, `to`, `length`,
   `invert_from`, `invert_to`, `gradient`), with a range or `none` as target.
6. **Drawing set.** The definition of a set may ask for `drainage` sheets: a plan strip and one longitudinal section for each system.
7. **Legend, status and stage** work as for every other layer. Every label comes from the keyed tables, in English and Czech.

## Invariants

One drawing model for PDF, DXF and SVG. The composer computes no hydraulic number. Goldens of sheets without drainage do not change.

## Acceptance criteria

1. The longitudinal section read back from DXF: each invert within 0.1 mm of paper at 1:500/1:50, distances exact.
2. A small golden of a scheme with two branches and a crossing-free layout; the same scheme after an edit elsewhere is identical.
3. The tables equal `drainage.list` in number and rounding; numbers through the language's format.
4. A project without drainage gives byte-identical sheets.
5. Pictures of a plan at 1:1000 and 1:200, a longitudinal section, a scheme and a table, judged one by one, en and cs.

## Out of scope

Reinforcement and shop drawings of manholes; automatic naming by a project's code.

## Verification

The drafting, writer, drawing-set and drawing-scenario tests, the string and catalogue gates, the client's sheet tests, a capture `drainage_sheets_1280`.

## Report back

The labels that found no place in the pictures; what the longitudinal section leaves out.
