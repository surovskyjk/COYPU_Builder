# T-180 — Sections and the corridor in the client: cross-section view, corridor surfaces, volumes, section editing

**Milestone:** P2.M3 Tracks, sections, earthworks. **Depends on:** T-179 (the backend), T-175 (the profile and
bands, the shared cursor), T-178 (parallel tracks).
**ADRs:** 0018 (sections, corridors, earthworks), 0001, 0012 §3 (a `cross-section` feature addon), 0013 (commands, jobs, stale results), 0016 (one file,
edited as text or in the app).

## Context

T-179 evaluates sections and builds corridors in the backend. P2.M3's exit has two parts:
- "a double track with a change of section and correct cant shows in 3D, in cross-section and in the
  volumes";
- "a section file edited as text and in the app is the same file".

This task is the client for both. The client draws what the backend returns; it computes no section geometry.

## Deliverables

- `client/addons/coypu_cross_section/` (new):
  - `cross_section_view.gd`: a dock panel;
  - `section_regions_panel.gd`;
  - `section_parameter_form.gd`;
  - `addon.cfg`.
- In `coypu_viewport`: corridor surfaces in the 3D view, by link code, through the existing chunked-mesh path
  that `alignment.track_mesh` uses, with a material per code.
- In `coypu_profile` (T-175): a volumes band, with cut and fill per 100 m and running totals.
- The backend, only where the contract needs it:
  - `section.get_text {section_ref}`;
  - `section.update_parameters {section_ref, values}`, which writes through T-171's round-trip writer, keeping
    comments and formatting;
  - `section.replace_text {section_ref, text}`, which validates and then replaces.

  These are commands, so they are undoable. They are tested in the backend.
- Tests, unit and live; a capture scenario `double_track_section`; the manual pages, in `en` and `cs`.

## Contract

1. **The cross-section view.** It shows `corridor.section` at the shared cursor station (T-175 §5):
   - ground, the components by link code, the point codes on hover, and the daylight points;
   - the track plane tilted by cant, as returned;
   - a dimension of the track spacing for a double track.

   Scroll steps the station by the spacing; Shift+scroll by 100 m. The view keeps its scale when it steps, and
   "Fit" refits. With no corridor built, the view says so and offers "Build corridor".
2. **The corridor in 3D.**
   - "Build corridor" starts the `corridor.build` job, with progress and cancel.
   - On completion, the `top` and `slope` surfaces are drawn, and `formation` can be toggled in Layers.
   - When the document's revision moves past the corridor's, the surfaces are marked stale with a subdued
     material and a badge in Layers. The job is re-run on demand, or automatically if the setting says so
     (default off).
   - A span-local rebuild (T-179 acceptance 5) refetches only the chunks it names.
3. **Section regions.**
   - The panel lists the selected design's regions: from, to, section, bindings, transition length.
   - Regions are added, split at the cursor station, merged and deleted with `section.assign`.
   - A region bound to `other_track` offers the design's derived tracks (T-178).
4. **Editing a section.**
   - **The parameter form** lists the section's parameters with their units and values; an expression is shown
     as typed. A change commits `section.update_parameters`. A refusal (a unit error, a cycle) shows the
     sentence with its line and column, and keeps the old value.
   - **"Edit as text"** opens the YAML in an editor dialog with line numbers. Save sends `section.replace_text`.
     Errors are listed with `line:column` and clicking one jumps to it.
   - Both paths change the same stored file. The form never reformats lines it did not change.
   - Built-in sections are read-only: "Duplicate to edit" makes a project copy.
5. **The volumes band** shows cut (one colour) and fill (another) per 100 m as bars, plus the running
   mass-haul line (cut − fill cumulative) on a secondary scale. The panel footer gives the totals with the
   corridor's revision.

## Acceptance criteria

1. **The exit scenario, in a live integration test and the capture:**
   - the Kralupy-derived design with a parallel track at 4.0 m and widening;
   - regions `heavy_rail_ballasted_double` with a change to a wider formation over 50 m;
   - the corridor built.

   The capture shows the 3D corridor, the cross-section in a canted curve with both track planes tilted, and
   the volumes band. The reviewer judges legibility.
2. **The same file.** Change a parameter in the form, then read the text. Exactly one line changed, and the
   comments are intact. Edit the text, then the form shows the new value. Undo of each restores the previous
   text byte for byte.
3. **Stale and rebuild.** A PI drag marks the corridor stale. The rebuild after it refetches only the named
   chunks (count them), and the volumes band updates.
4. **Cancel.** Cancelling a corridor build leaves the previous corridor shown, still marked stale, with no
   partial surfaces.
5. **Refusals.** A unit error in the form, a YAML syntax error in the text, and a parameter cycle each show
   their sentence and position, and change nothing.
6. **No geometry in the client** (as in T-174 acceptance 7). `check_deps` passes with the new addon.

## Out of scope

- A graphical component editor (drag points of a component): Phase 5. Components are edited as text.
- Sheets and printed cross-sections: Phase 4.
