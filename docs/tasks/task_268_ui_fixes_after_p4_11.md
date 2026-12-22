# T-268 — Fix round after P4-11: the Inspector at 1280 px, sources in every editor, plurals, sheet names, the junction picker by mode, and picks that terrain hides (client, backend)

**Milestone:** Phase 4, fix round. **Depends on:** T-266 and T-267 on master.
**ADRs:** 0030 (values and their sources), 0019 (localisation), 0023 (drawings), 0021 (rules and
checks), 0026 (XR), 0029 (structures, the pick occluder of T-262).
**Estimate:** medium to large, M–L, 6–9 h.

## Context

The reviews of T-263 to T-266 left small findings that a user meets on the first day: a panel that scrolls
sideways, a summary that says "1 rule packs", sheet names cut to a few letters, values without their source in
three editors, and a VR pointer that picks through the ground. `ROADMAP.md` has each one under its number. This
task closes them:

| Finding | What the user sees |
|---|---|
| F376 | At 1280 px the Inspector shows a horizontal scroll bar and cuts the right edges of its fields |
| F377 | After a pack import the Library panel may open by itself |
| F380 | The section parameter form, the assembly editor and the layout-rule dialog show no source for a value |
| F382 | "1 rule packs"; the bundled Czech pack reports its README and recipe as "2 files ignored" |
| F359 | At 1280 px the sheet list cuts sheet and set names to a few letters |
| F358 | A sheet's own issue reads "has no value on 1 sheet(s) of the set": the sheet counts itself |
| F360 | A set generated again in place (`drawing.generate_set`'s `replace`) has no button |
| F365 | In a tram project the Junctions tab's family picker shows a heavy-rail family first |
| F368 | At 1280 px the File group's More ▾ is a text-only button that sits lower than its neighbours |
| F353 | Terrain hides a mouse pick, but not an X-ray pick or the VR pointer's `pick_ray` |

## Deliverables

- The client addons the findings name: `coypu_shell` (the Inspector panel, the ribbon's File group),
  `coypu_library` (pack import, object Inspector section), `coypu_cross_section` (section parameter form),
  the assembly editor and layout-rule dialog wherever they live, `coypu_sheets` (sheet list, set actions),
  `coypu_junctions` (family picker), `coypu_viewport` (picks), the VR pointer's pick.
- `backend/packages/server/src/coypu_server/pack_views.py` (F382's ignored files) and
  `backend/packages/drafting/src/coypu_drafting/message_keys.py` (F358), with their tests.
- `client/locale/coypu.pot` and the message catalogues, regenerated.
- The manual's pictures that show a changed panel, captured again by their existing scenarios.
- This file's **As built**.

## Contract

1. **The Inspector fits its panel (F376).**
   - At 1280 × 800 and 1600 × 900 the Inspector never needs a horizontal scroll bar, for every subject that
     the `inspector`, `systems`, `structures_authoring` and `tutorial_35_czech_pack` captures show.
   - A row that is too long is cut with an ellipsis, and its tooltip holds the whole text. A field shrinks to
     the panel's width.
   - The panel's horizontal scrolling is off: `horizontal_scroll_mode` disabled, or the content's minimum
     width bounded by the panel.
2. **The Library panel after a pack import (F377).** Find out whether a successful import opens the Library
   panel. If it does, the import leaves the panels as they were, and says in the status bar what it imported. A
   test shows the panels' state before and after.
3. **Sources in the three other editors (F380).**
   - Show the source of a value wherever the wire already carries it (`SectionInfo.sources`,
     `ParameterDTO.source`): in the section parameter form, the assembly editor and the layout-rule dialog.
   - Use `SourceText` from `coypu_core` and the same **typical** and **overridden** tags and tooltips as the
     section regions panel and the object Inspector.
   - A value without a source shows no tag. Nothing new goes on the wire.
4. **Plurals and the bundled pack's own files (F382).**
   - Every count in the Import pack dialog's summary goes through `TranslationServer.translate_plural` with
     singular and plural forms.
   - Look for other summaries in the client that put a count before a plural noun through `translate`, and
     report each one you find. Fix those in the dialogs this task touches.
   - `catalogue.inspect_pack` stops listing a pack's own files as ignored. Its own files are a `README.md`
     (any case) and any `*.recipe.yaml` at the pack's root. Other files outside the kind folders are still
     listed.
   - The field's comment in `messages_packs.py` and the protocol docs say so.
5. **Sheet names at 1280 px (F359).**
   - In the sheet list, a sheet's or set's name that does not fit is cut with an ellipsis, and its tooltip holds
     the whole name. The code stays visible in full.
   - If the list can be wider at 1280 px without cutting the sheet view, widen it, and say by how much.
6. **A sheet's own issue (F358).**
   - On a sheet, the issue about a title-block field without a value reads "has no value on this sheet".
   - In the set's issue list and in the export it keeps the count, as "on {sheets} of the set's sheets", with
     plural forms.
   - New message keys get their entries in the message catalogue the way ADR 0019 says.
7. **Regenerate a set (F360).**
   - A set's context menu, or its row's action button, gains **Regenerate…**.
   - It sends `drawing.generate_set` with `replace`, after a confirmation that names the set and says that
     sheet codes and the title block are kept.
   - One undoable command, as the backend already makes it.
8. **The junction picker by mode (F365).** The Junctions tab's family picker lists first the families of the
   edited design's mode, then the others under a separator. A tram design lists tram families first.
9. **More ▾ (F368).** The File group's More ▾ gets an icon from the existing icon set and lines up with its
   neighbours at 1280 px and 1600 px, as `ribbon_look_1280` and `ribbon_tabs_1280` show.
10. **Picks that terrain hides (F353).**
    - The X-ray pick and the VR pointer's `pick_ray` use the same occluder as a mouse pick (T-262,
      `ContextPicker.set_occluder`). A hit behind the terrain by more than the occluder's tolerance does not
      count.
    - X-ray mode still picks through what it draws as see-through. Terrain is not drawn see-through, so it
      hides, as it does for the mouse.

## Acceptance criteria

1. Unit tests cover each contract: the Inspector's minimum width at 1280 px; the three editors' tags; the
   plural forms (1 and 2); the pack's own files not ignored, with another file still ignored; the sheet name's
   ellipsis and tooltip; both F358 messages; Regenerate's request; the picker's order for a tram and a
   heavy-rail design; the X-ray and VR picks hidden by a terrain occluder, and not hidden without one.
2. Captures, run with `COYPU_CAPTURE_SCREEN=0`:
   - `inspector`, `systems`, `structures_authoring`, `tutorial_35_czech_pack`, `sheets`, `sheets_1600`,
     `tutorial_33_packs`, `ribbon_look_1280` and `ribbon_tabs_1280` pass;
   - you view every picture that changed, and none shows a horizontal scroll bar in the Inspector.
   The manual's pictures from these scenarios are captured again where they changed, and listed in the report.
3. `coypu.pot` and the catalogues are regenerated, and `extract_strings.py --check` and `check_strings.py`
   pass.
4. Gates clean: ruff, the format check, `check_deps.py`, and the generators' `--check`. The backend tests of
   the pack commands and the drafting messages, the client unit suite, and the live suites of the panels you
   touched also pass.
5. No golden or pin changes, unless a message key's change moves a sheet golden. In that case it is regenerated
   with `tools/make_golden.py` and listed.

## Out of scope

- A tabular check report (F379), the Czech structure gauge (F378), and anything in junction geometry.
- VR streaming (F349) and other VR work.

## As built (2026-12-22)

- **The Inspector (F376).** Measured in the four captures: only the `tutorial_35_czech_pack` shots of a
  design's sections were too wide. In a 320 px card the region's section choice asked for 334 px (the
  section's whole title) and the section parameter rows for 300 px (a 110 px caption, the field and an
  unclipped value).
  - `DockPanel.bound_width()` puts a `WidthBound` container (an inner class) between the scroll and the
    margin. Its least width is none, and its child takes its width. The scroll's horizontal mode is
    `SCROLL_MODE_DISABLED`. The shell calls it for the Inspector only (`is_width_bound()` says so). A row
    that cannot shrink is cut at the card's edge instead of scrolling.
  - The region's section choice clips with an ellipsis, and its tooltip starts with the whole title.
  - A section parameter row's caption, field and value each have a least width (64, 48 and 40 px) and
    share the rest. The caption and the value end in an ellipsis, with tooltips.
  - `test_inspector_fits` puts those rows in the shell's Inspector at 1280 × 800 and 1600 × 900, in both
    presets. The body asks for 245 px; it has 312 px in Engineering, and 252 or 292 px in Sandbox.
  - `test_shell_dock_width` now asserts the disabled scroll and no sideways bar, where it asserted
    `SCROLL_MODE_AUTO` (T-199).
- **Pack import (F377).** It did open the Library: `LibraryEditor._on_pack_imported` called
  `show_panel(true)`. Now it only reads the catalogue again and keeps the status-bar line, whose counts take
  their plural forms. The test runs the import with the library hidden and again with it shown, and the
  library stays as it was each time.
- **Sources in three editors (F380).** All three use `SourceText`'s tooltip, **typical** tag and
  **overridden** tag. A value without a source has neither tag.
  - The section parameter form has `set_sources()`. The corridor editor gives it the region panel's
    `sources_of(ref)` from `section.list`. The form shows the source tooltip and the **typical** tag. It
    edits the section file itself, so no value of its own replaces a sourced one, and it never shows
    **overridden**.
  - The assembly editor's `_row` takes a source and the overridden flag.
    - A part's parameter has its definition's source (`ParameterDTO.source` from the library). It is
      overridden when the assembly passes a value down.
    - The assembly's own parameter has the source of the library entry with the assembly's name. It is
      overridden when its text is not that entry's.
  - The layout-rule dialog shows a parameter's source. The **overridden** tag shows while the value is not
    the rule's default, and it updates as the user types. `parameter_row(name)` is the test seam.
- **Plurals and the pack's own files (F382).**
  - Every count in the Import pack summary goes through `translate_plural`. The "held already" line now
    reads "%s definition(s) the project holds already, unchanged", so that it has a noun to inflect.
  - The sheet list's set tooltip and its unplaced-label tooltip also take plural forms.
  - `pack_views._own` passes over a root `README.md` (in any case) and any root `*.recipe.yaml`. Other files,
    including those two names in a subfolder, are still listed.
- **Sheet names (F359).** Set and sheet rows end in an ellipsis, with the whole name in their tooltips. The
  code column is unchanged. `LIST_NARROW_W_PX` went from 200 to 232 px (+32). At 1280 px the toolbar's least
  width is 376 px, beside a fit area of 442 px (Engineering) and 498 px (Sandbox).
  `test_sheets_view_page` now asserts that the toolbar fits.
- **A sheet's own issue (F358).**
  - `drawing.titleblock_missing` now carries `{label, field, set}` and reads "... has no value on this sheet
    ({set})". The `sheets` argument, always 1 on a sheet, is gone.
  - The export's merged issue has a new key, `drawing.titleblock_missing_set {label, field, sheets, set}`.
    It reads "... has no value on {sheets} of the set's sheets ({set})".
  - The backend's English templates have no plural forms, so the wording reads right for any count.
  - The drawing-issue guard (`test_drawing_issue_messages`) requires an issue's arguments to equal its
    template's fields; that is why `sheets` left the sheet's own issue.
- **Regenerate (F360).** The set's menu gains Regenerate…. It opens the Generate dialog in a regenerate mode
  whose title, hint and OK button (Regenerate) name the set and say what is kept; that dialog is the
  confirmation. The request is `drawing.generate_set` with `replace`, and without a name.
  - A set does not store the drawing set, design and range it was made from, so the dialog starts at the
    active design and its whole range, as Generate does.
- **Junction picker (F365).** The picker lists the edited design's families by kind first. Each other mode
  follows under a separator "Other mode: …", its families by kind and name.
  - A kept family of another mode is not chosen again; the first family of the mode is chosen instead.
  - The mode is the selected track's, else the mode of most designs (`JunctionEditor.project_mode`). The
    picker refills when the designs change.
- **More ▾ (F368).** The icon set had no icon for "more", so `file_more.svg` is new line art in the set's
  style (24 px grid, 2 px stroke): three dots. A first try, three dots on a page, blurred into a dash at the
  ribbon's size. The icon is listed in the icons' `LICENSE`. More takes the ribbon's icon size and
  alignment, and at 1280 px its top and height equal Open's. Its label sits about 1 px lower than its
  neighbours', as every ▾ menu's label in the ribbon does.
- **Manual.** Captured again: `35-bundled-summary`, `35-section-sources`, `35-issue-source`,
  `35-pack-details` and `33-pack-summary`. Chapter 33 (en, cs) now says that the pack's own root files are
  not listed. Chapter 25 (en, cs) gives the two title-block sentences.
- **Picks behind the terrain (F353).**
  - `TerrainOcclusion.set_xray_zone()` takes main's `xray_zone()`: `{focus, radius}` in X-ray, otherwise
    empty. A terrain hit that X-ray draws see-through (the layer's opacity times
    `TerrainMaterial.xray_zone_at` is below 0.5) is walked past, so X-ray picks through its zone and the
    terrain hides outside it.
  - Tile transforms are taken in the world node's frame, so VR's table top is handled.
  - `main.pick_ray` passes `ContextField.occluder()`. `pick_ray_in` keeps the nearest hit unless the
    occluder puts it behind the terrain by more than the slack; then it returns the terrain hit, or nothing.
  - `XrPointingCollision.cast()` is now `body_cast()` and `terrain_cast()` together.
