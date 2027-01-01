# 17. Checks

[Contents](index.md) · [Česky](../cs/17-checks.md)

Builder checks each design against a **rule pack**: a file of limits such as the smallest radius, the largest
cant or the smallest spacing between two tracks. The checks list every place where a design breaks a limit,
mark it in the 3D view, the plan view and the bands under the profile, and follow your edits as you make them.
Builder computes every issue in its backend; the window only shows them.

## Rule packs

Nothing is checked until a rule pack is active for the design's mode (heavy rail, tram, trolleybus or service
road). The menu **Rules ▾** on the **Review** tab of the ribbon ticks the active pack of the selected
design's mode:

- the tick is at the active pack, or at **No rule pack**. The menu lists the project's own packs, the
  bundled packs with sources ([chapter 35](35-czech-pack.md#the-building-rules)) and the example packs, and
  ends with **Import rule pack…**;
- **Import rule pack…** reads a pack file (`.yaml`) into the project. When the pack covers the mode, it becomes
  that mode's active pack. A pack with a mistake is refused, and the status bar names the line and column;
- choosing another pack, or **No rule pack**, is one change: **Ctrl+Z** undoes it.

Builder ships four **example packs**, one for each mode. Their values are round numbers made up for trying the
checks: they are not taken from any standard. The rule pack of your own project governs. Import it and make it
active before you rely on a check.

## Running the checks

- **Run checks** checks every design against the active packs. While it runs, the button shows the progress
  and reads **Cancel**; a cancelled run keeps the previous result.
- The button beside it shows the open issues by severity: red errors, amber warnings and blue information.
  Press it to open the issue list.
- Every change of the project starts a new run by itself a moment later, while a pack is active.
- Some limits of a pack change on a given day. **Settings…** has a **Date for rules**: the checks read the limits
  valid on that date. Type it as `2027-01-01` and press **Set**, or leave it empty for today's date. The date is
  kept in the project, and **Ctrl+Z** takes it back.

## Live checks while you edit

Each design edit, such as a PI drag, a radius, a cant or a line speed, comes back with the checks of the stations
it changed. The list, the view and the bands show them at once. The rest of the result is marked out of date until
the next run of the whole project has finished. **Ctrl+Z** takes the live issues of the edit it undoes back with
it.

## The issue list

The list opens under the Inspector, which gives it the lower part of its column, in both styles.

- The header names the pack, the first eight characters of its hash and the revision checked. While the result is
  older than the project, a note with a dashed edge says so, and **Run checks** in it checks again.
- Each row shows the severity (a triangle for a warning, an octagon for an error), what is wrong (for example *The
  radius at PI 4 is below the minimum*) and the station where it starts.
- Select a row to read its details below the rows: the design or the object, the stations in km, the value
  against the limit with units, the rule with its source, and your note. Drag the divider to give the details
  more room; its place is kept for the next session. In a wide panel the details stand beside the rows.
- The rows are sorted by severity, then design, then station. **Filter** opens four lists that show one mode, one
  family of checks, one severity or one design. Its label counts the filters in use.
- **Go to** (or **Enter**) selects the design, moves the station cursor to the start of the issue and shows its
  stations: the 3D view flies to them, and the plan view centres on them.
- **Accept…** asks for a note and marks the issue accepted. An accepted issue turns grey, moves to the end and
  is not counted as open. **Reopen…** takes the acceptance back. Both can be undone.
- **Not checked** at the bottom lists each check that did not run, because the pack sets no limit for it or
  because it reads a corridor: the design's corridor is not built, is out of date, or cannot be built while a
  terrain of the project is not available. Such a check did not pass: it was not made.

With no pack active, the list says so and offers the four example packs. A mode that your designs use and no
active pack serves is named at the top of the list, **Not checked: no active rule pack for Tram** for example,
with a button for each bundled pack that serves it. **The checks found nothing** speaks only of the other modes.

## The check report

The list shows what is wrong. The **Report** tab above it shows every rule of the active packs, so you also see
what passed and what could not be checked.

![The check report under the Inspector, with a rule selected](../img/17-check-report.png)

- The totals on top count the rules that **passed**, those **with issues** and those **not checked**.
- Each line is one rule: its limit, the worst value found and the number of issues. A check with several rules,
  for example one per speed, is a heading over them. A tick is a pass, a triangle a warning, an octagon an error
  and a dash a rule that was not checked.
- The two dropdowns show one result or one rule pack. A click on a column's title sorts by it; the second click
  turns the order round, and the third gives the first order back.
- A click on a rule (or **Enter**) goes to the place of its worst value. The text below gives the result, the
  place, the parameter of the pack and its source, and says **typical value** when no rule gives the limit. For a
  rule that was not checked it says why: the pack has no such limit, the corridor is not built, no alignment has
  that speed or category, or the project has nothing to check.
- **Out of date** stands above the list after an edit, and the values are grey until
  **Run checks** beside it runs them again.
- **Export report…** writes the report in the language of the window: an Excel workbook with a summary and a
  sheet for each group of checks, or a PDF on A4 pages. Both name the project, the packs with their hashes and
  the date the rules are read at, and take the owner and the names of the people from the title block of the
  first sheet set. **Cancel export** stops the writing, and no file is left.

The same report comes from the [command line](08-command-line-tools.md#check--check-a-project-against-its-rule-packs).

## Checks in the view and in the bands

- In the 3D view and in the plan view, an issue with stations is a coloured band along its design over those
  stations, in its severity's colour. An issue without stations is a round marker. Point at one to read what is
  wrong.
- **Checks** in the view mode menu (**V** steps to it) dims the scene and shows only a marker at each issue.
- In edit mode, the bands under the profile end with a **Checks** row: one coloured span per issue over its
  stations. Hide it from the **Bands ▾** menu like any other band.

## Objects: the gauge and clashes

Some checks read the objects of the project: the objects you place, the ones a rule generates (catenary masts,
signals, platforms), and the bridges and tunnels. These two are the main ones; others look at platforms, crossings and
the free space beside the track, when the pack sets their limits.

- **Gauge clearance** cuts each object near a design across the track at its ends and at least every metre,
  with the track's cant, and compares the cut with the structure gauge outline the pack names. An object that
  comes closer to the outline than the pack's clearance, or enters it, is an issue over the stations where it
  does. Its value is the smallest distance in metres, negative inside the outline. When the pack gives a
  widening for curves, the outline is widened by it; when it gives none, the outline is used as it is and the
  issue says so. Each part of an object is measured by its own shape, so a ramp beside a skew crossing is not
  reported for the empty corners of the box around it. Buffer stops, wheel stops and a crossing's deck are meant
  to stand on the track: they are checked against the neighbouring tracks only.
- **Object clashes** finds two objects that overlap by more than the pack's clash tolerance. Objects of one
  generator never clash with each other, and neither do two objects attached to each other (a mast and its
  foundation) or two bays of a railing that share a post. A platform, a bridge deck and a tunnel lining count as their shape swept along the track.

## Cables

**Run checks** also checks the cable routes of the project, and the report has them under **Cables**: the cover
over the cables, the distance of power cables from signalling and telecom cables, of buried cables from a track's
axis and from foundations, a cable without an object at an end, a piece that lost its track, and a buried piece
through a bridge or a tunnel. Of several active packs the strictest limit is taken, and the report names its pack
and its source. A pack without a limit for cables leaves its row **not checked**; the Czech packs give none, so
write your operator's limits into a pack of your own. An issue stands at its place on the nearest design. The
live checks while you edit leave the cables out: the next full run has them.

## The live checks of objects

Placing, moving, changing or deleting an object, running a generator and placing or changing a structure each
come back with the live checks of the stations the objects stand on, before and after the change.

In the issue list, **Go to** (or **Enter**) on an object's issue selects the object and flies the 3D view to
it; a clash selects the first of its two objects. In the view, such an issue is a round marker at the object.
On an issue of the drainage or of a cable it selects the pipe, the ditch, the manhole or the cable and shows it.

## The line speed of a design

The Inspector of an alignment design has a **Line speed** field in km/h. Empty means none: each curve then takes
its speed from the rule pack. A line speed is the speed every check of the design takes, for example the cant
deficiency of each curve. It must be above 0 and at most 400 km/h. Setting it is one change, and the reply
brings the design's live checks.

## Keys

| Key | In the issue list |
|---|---|
| **F6** | Moves the keys between the regions; the open issue list is one of them |
| **Up**, **Down** | Move between the rows |
| **Enter** | Goes to the issue of the row |
| **Esc** | Returns the keys to the view |

---

Previous: [Parallel tracks](16-parallel-tracks.md) · [Contents](index.md) · Next: [Library and
placement](18-library-and-placement.md)
