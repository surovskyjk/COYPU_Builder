# T-322: How volumes are measured is the user's choice

**Milestone:** Phase 4, engineering. **Depends on:** T-211, T-217, T-297, T-317. **ADR:** 0027. **Closes:** F533, F479.
The user's decision of 2026-12-26: both questions, from which ground the fill counts and whether the sleepers' space belongs to the ballast,
are the user's to answer, and the app can give the volume of any solid, which may stand for one material.

## Contract, in this order (cut from the end)

1. **Two project settings** in `coypu_document/settings.py`, of a new kind `choice`:
   - `measure.fill_from`: `original_ground` (default, as today) or `stripped_ground`, the ground after its topsoil is taken off;
   - `measure.ballast_sleepers`: `included` (default, as today) or `deducted`.
   They are set by `project.set_setting`, undone like any edit, saved with the project, and make a quantity result stale, not the corridor.
2. **Both numbers are always known.** The corridor keeps both fills per section, and `Volumes` both sums. A quantity record that depends on
   a rule says so: `QuantityDTO.basis: str = ""` (the setting's value) and `QuantityDTO.other: tuple[OtherValueDTO, ...] = ()`, with
   `OtherValueDTO(basis: str, value: float)`. `value` follows the setting; prices, groups, comparisons and exports read `value`.
   The codes stay as they are.
3. **The sleepers' space.** A section may give `sleeper_volume`; without it the volume of the sleeper the app draws is taken. The basis
   says which. Only the part inside the bed's outline counts, and junctions keep their own rule.
4. **Fill by material.** A fill rule may have `zones`, from the top down: `{code, depth, title?, material?}`, the last one without a depth.
   A zone is the part of the fill within its depth below the formation's line carried on outwards. Each is measured as
   `earthworks.fill.<code>`, and their sum is the fill to 1e-9. Without `zones` nothing changes.
5. **The volume of a solid.** A new read `corridor.solids {design_id, station_from?, station_to?}` gives each solid of the corridor (the
   layers, the fill and its zones, the cut, the topsoil) with its title, material, volume between the stations, its basis and other value,
   and its area at `station` if given. Ends between two sections are interpolated as the volumes are integrated.
   **In the app:** a selected corridor surface or region shows *Volumes* in the Inspector: the solids, *from* and *to* (the region's range at first,
   *From the cursor*), and *Copy as a table*.
6. **Where the choice is made and seen.** *Measuring rules…* in the **Quantities** group: two questions in plain words with a small drawing
   each, and what the present project would give either way, in m³. The Quantities panel, the workbook, the PDF and an estimate name the
   rules once at their top. A record's other value shows in its tooltip.
7. **IFC.** Where the schema's own quantity sets hold both a gross and a net volume, both are written, whatever the setting.

## Limits

- With the default settings every number stays as it is, to the bit: goldens, scenarios and pins do not move.
- T-320 works in the same evaluator at the same time: keep your edits in `sections/evaluate.py` small and in the earthworks' part.

## Acceptance criteria

1. One test per point that fails at the base; the stripped fill and the zones against polygons computed in the test by other means, at cant,
   on a cross slope, with berms, a broken slope, a toe ditch and a cut on one side.
2. A test that every consumer of a quantity (panel, workbook, PDF, sheet, comparison, estimate, IFC) reads the value of the setting.
3. Pictures of the dialog and the Inspector (en, cs). Chapter 24 (en, cs), `quantities.md`, `earthworks.md`, ADR 0027 (amended).

## Report back

Both values of scenario 1, scenario 2 and the Czech double-track example, in one table.
