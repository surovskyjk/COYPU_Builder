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
   A zone is the part of the fill within its depth below the line the fill begins at (the bottom of the sub-ballast where there is one, else the
   formation; amended in review), carried on outwards. Each is measured as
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

## As built

- **Settings.** `coypu_document/settings.py` has the kind `choice` and the two keys. `coypu_design/quantities/rules.py` holds the same names as `MeasureRules`.
- **The stripped fill** is `∫ max(0, template − (ground − strip)) dx`, with its own first moment. The strip along a cut's crest and beyond the outer face of a toe
  ditch is not filled. In `evaluate.py` it is a third value beside the cut and the fill (`_parts_of`, `_moments_of`, `_toe_ditch`, `_add_moments`, `_earthworks`).
- **Zones** are in `sections/fills.py`. `depth` is the depth of a zone's lower face below the top of the fill, so the depths grow downwards. They stand in the shared
  fill rule only. In the quantities they take the fill's place; the volumes and `corridor.solids` keep the whole fill too. A zone without a price of its own takes the fill's.
- **Records.** The wire's record is `QuantityRecordDTO`, not `QuantityDTO`; it and a group's sum have `basis` and `other`. Beyond the contract: `sleepers`
  (`section`, `mass` or `drawn`), and `rules`, `project_rules`, `rule_totals` and `junction_beds` of `quantities.get`, for the client adds nothing up. A comparison
  measures both sides by the project's rules now.
- **The sleepers' space** (`quantities/sleeper_space.py`) is the body `sleeper_meshes.gd` draws, cut into slices, measured inside the bed's outline and scaled
  to the section's `sleeper_volume`, else to its mass over the material's density. `test_sleeper_volume.gd` and `test_measuring_rules.py` hold the same six drawn volumes.
  The taken space has no moment of its own. A track without sleepers has a bed that no rule changes.
- **Layers need no ground** (a fault of the base): `layer_measure` counts each pair whose polygons are finite. The length in structures is in `not_measured`.
- **Solids** (`quantities/solids.py`, `solid_views.py`). The solids of a whole corridor are its records. Only the sections of the range are measured: 0.04 s for 400 m of
  a 16 km double track, 0.8 s for all of it. A layer (`areas`) may have a `title` and a `material`. A corridor that is not current gives the reason.
- **Client.** `measure_rules_dialog.gd` under the group's **▾**, `solids_inspector_section.gd` in the Inspector of a corridor's place and of a design, two signals on the
  `EventBus` (`corridor_built`, `corridor_region_selected`).
- **Reports** by the default rules are as before. By another, a last column "Measured" says the rule of each value; the workbook always ends with the sheet *Measuring rules*.
  A drawing sheet's quantity table has rows for the rules. The repository has no PDF of the quantities apart from drawing sheets.
- **IFC.** `Qto_CourseBaseQuantities` has a gross volume and no net one: `Volume` follows the rule, `GrossVolume` has the sleepers' space, `<code>.net` in
  `COYPU_Quantities` has not. `COYPU_Measuring` says the rule in words.

**Both values** (m³):

| | Fill, original ground | Fill, stripped ground | Ballast, with the sleepers | Ballast, without |
|---|---|---|---|---|
| Scenario 1, base variant, without its junctions' own beds (808.98) | 192 014.94 | 202 956.92 | 22 358.48 | 20 440.65 |
| Scenario 2, whose tram sections strip no topsoil and have no ballast bed | 17 260.34 | 17 260.34 | – | – |
| `cz_hr_double_60e2_b91s1`, 1600 m straight on a 3 m bank, tracks 4 m apart | 41 457.27 | 45 431.67 | 8 129.64 | 7 475.75 |

**Left.** The profile's volume band and a cross-section's areas stay on the original ground. A junction's own bed keeps the bearers' space.
