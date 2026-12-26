# 22. Sections and earthworks

[Česky](../cs/22-sections-and-earthworks.md) · [Contents](index.md)

A **section** describes a track's cross-section: the rails, the ballast, the formation, the cess, and how
the slopes run down or up to the ground. A design gets its sections by **regions**: each region is a station
range with one section. From the regions and the terrain Builder builds the **corridor**: a cross-section at
every metre, the surfaces between them in the 3D view, and the cut and fill volumes.

Builder ships synthetic example sections for heavy rail, trams and trolleybuses. Their dimensions are round
example values, not taken from any standard or rule book; set them to your own rules before you rely on the
volumes.

The commands are in the **Sections** group of the ribbon's **Construct** tab:

| Command | Does |
|---|---|
| **Build corridor** | Builds the corridor of the selected design. Press it again while it runs to stop the build |
| **Cross-section** | Shows or hides the cross-section panel |

## Section regions

Select a design (on the Layers panel or in the view) and look in the **Inspector**: under the design's rows
the **Section regions** list each region with its stations, its section, the track each of its roles follows,
and its **Transition** length.

- **Add region** adds a region after the last one, to the end of the design; on a design with none, one over
  the whole design.
- **Split at cursor** splits a region in two at the shared cursor's station. Put the cursor there first: hover
  the profile, or step the cross-section to the station.
- **Merge with next** joins a region and the next one; the first region's section covers both.
- **Delete** removes a region.
- The section list chooses the region's section. A double-track section has the role **Other track**: choose
  one of the design's parallel tracks there (see [Parallel tracks](16-parallel-tracks.md)), and the second
  track's ballast and formation follow it, on either side, at its own spacing, level and cant. The cable trough stays
  in the outer cess of the design's own track. Where the second track begins or ends inside the region, one track is
  laid on the rest. Builder says from where to where the second track is missing, or that it lies elsewhere than the
  section declares, with both spacings: below the regions, after a build, in the cross-section and beside the
  quantities. The volumes always follow the real spacing. A section kept in a project from before this follows
  the declared spacing only, and the sentence then says that its volumes are wrong: take the section from its pack again.
- **Transition** blends the section before into this one over that many metres at the region's start, so a
  wider formation does not start with a step.

Each change is one entry in the history: **Ctrl+Z** undoes it.

## Section parameters

Click a region's stations to choose it. **▸ The section's own values, for every region that uses it** below the list
opens its section's **parameters**, in named groups with a search: each with its expression as the file holds it (a
number with its unit, or a formula of other parameters). Under a formula stands the value Builder computed from it,
with its unit. A change there holds in every region that uses the section.

Change an expression and press **Enter**: Builder rewrites only that line of the section file and keeps every
other line, comments included. When the new value cannot be used, for example a length without a unit, a
unit that does not match, or two parameters that depend on each other, the field shows why with the line and
column of the file, and the old value stays.

**Edit as text…** opens the whole section file with line numbers: its components, links, daylight and slope
rules. **Save** checks the file first. When it cannot be read, the list under the editor shows each problem as
`line:column` with its reason; click one to put the cursor there. Nothing changes until a save is accepted.
The form and the text edit the same file, and each save is one history entry.

The example sections are read-only. **Duplicate to edit** copies the section into the project under a new
name and points this design's regions at the copy, which you can then change.

### A region's own values

A region can change a parameter of its section without a copy of the file. Under a region's stations, **▸ Parameters**
opens the section's parameters in groups: *Track*, *Ballast bed*, *Two tracks*, *Formation*, *Slopes and ditches* and
*Other*. Each has a plain name and, under it, its name in the file; hold the pointer over the name to see its source.
**Find a parameter** finds both names and the groups, so `crown` shows every width of the ballast's crown.
**▸ Computed values** at the end of a group holds what the section works out from the other parameters, such as the
foot of the bed; you set the others instead.

A parameter gets its value in one of three ways. The small menu under its value says which, and changes it:

| Way | Means |
|---|---|
| **From the section** | The section's own value, shown in grey: what it comes to at the cursor, or at the region's start while the cursor is elsewhere |
| **Same along the region** | One value for the whole region. Typing a value in the field, for example `1:2` for `cut_slope`, chooses it; clearing the field goes back to the section's value |
| **Changes along the track** | A table of stations and values: straight between two points, and constant before the first and after the last |

A table opens under its parameter with a graph. Curves are shaded, transitions lighter, and the black line is the
shared cursor with the value there. Drag a point along the track or up and down, double-click to add one, and
zoom with **Ctrl**+wheel. The rows below take the station and the value with its unit; **×** deletes a point, and
**Add at the cursor** adds one where the cursor stands. A sleeper, a fastening and a rail profile cannot change
gradually, and the track spacing is that of your second track, so they have no table. Every change is one history
entry. A value that cannot be used stays in its field in red, with the reason under it.

![The Inspector with the crown of the ballast bed 5 cm wider from km 15.005 to km 15.035: the graph with four points, the cursor, and the table below](../img/22-parameter-along-the-track.png)

**Example: a crown 5 cm wider over 30 m.**

1. Put the cursor where the widening begins, for example at km 15.000.
2. Under **▸ Parameters** type `crown` in the search. Open the small menu of *Crown beyond sleeper* and choose
   **Change from here to there…**
3. Type `+5 cm` as the **New value**, 5 m in **Over**, and 30 m in **Back again after**. The graph and the sentence
   show what will be written: 0.4 m up to km 15.000, 0.45 m from km 15.005 to km 15.035, and 0.4 m again from km 15.040.
4. Press **Change**.

`+5 cm` and `-5 cm` are differences to the value before, and `+5 %` of a length is five per cent of it. A value below
zero is written with an equals sign, `= -5 cm`. Without **Back again after**, the new value holds up to that length
before the next point of the table, then goes to that point's value; the sentence says it.

### One ballast bed or two

In a double-track section the group *Two tracks* starts with the bed at a glance: **One bed**, **Two beds**, **By the
spacing**, the section's own rule, which parts them where the tracks lie far enough apart, or **Changes along the
track**, by a table. **Split here** makes two beds out of one from the cursor on, over the length beside it; where
there are two beds, it reads **Join here**. The new state holds up to the first later point that has it already.

**Example: two beds from km 15.250 on.** Put the cursor at km 15.200, open *Two tracks*, leave 50 m and press **Split
here**. The beds part over the 50 m before km 15.250, and from there on each track has its own. In between, the
cross-section panel says how far they are apart.

### The ballast bed in curves

Welded rail expands in the heat and pushes the track outwards in a curve, so the bed there is made wider, and in a
tighter curve also higher, on the outer side. **Welded rail** in the group *Ballast bed* switches this on. The line
under it names the shape at the cursor and the reason, and says when the curve needs sleeper anchors.

**Example: the bed of a curve with the radius 377 m.** The built-in double-track section makes the bed 5 cm wider below
500 m, and also 10 cm higher at its edge below 450 m.

1. Put the cursor in the curve and press **Yes** beside **Welded rail**. The line reads *At the cursor: widened and
   raised bed, since the curve's radius is 377 m, below 450 m*.
2. Move the cursor towards the straight. Where the shape changes, over 5 m, the line reads for example *on the way to
   the widened bed, 2.6 of 5 cm wider*. Steel Y sleepers keep the basic bed.
3. Your own rule has other limits? Change *Bed wider in curves by*, *Bed edge raised in curves by*, *Basic bed from
   radius* and *Widened bed from radius* below, for this region or along the track.

![The cross-section of a double track in a curve: the bed widened and raised on the outer side, named under the drawing](../img/22-ballast-bed-in-a-curve.png)

### Sleepers, fastenings and rails

![Concrete, twin-block, timber and steel Y sleepers with their rail fastenings](../img/22-track-detail.png)

A section also chooses what its track is made of. Three of its parameters take a name instead of a number:

| Parameter | Names |
|---|---|
| `sleeper_type` | `concrete_mono` (one piece), `concrete_twin` (two blocks and a bar), `timber`, `steel_trough`, `steel_y`, `slab_block`, `none` |
| `fastening_type` | `elastic_clip`, `tension_clamp`, `rigid_plate`, `none` |
| `rail_profile` | `rail_heavy`, `rail_medium`, `rail_light`, `rail_grooved` (street track) |

Set one in the parameters or as a region's own value, for example `timber`, and the 3D view draws the track so. The
sizes follow too: `sleeper_length`, `sleeper_width`, `sleeper_height`, `sleeper_spacing`, `rail_height`, `rail_head_width` and
`rail_foot_width`. A name Builder does not know is refused with the list of those it takes.

The ballast is as wide as the section says: its `ballast_shoulder` past the sleepers' ends, or its `ballast_crown` from the
track's axis. In a canted curve the bed tilts with the track, and its sides run down to the formation, which does
not tilt: the outer side is longer than the inner one. The formation widens with it. The path beside the track keeps
the width it has on a straight, on the outer side too, and the formation's edge, the ditch and the cable trough move
out with the ballast's toe, 0.8 m at 150 mm of cant in the single section of heavy rail; the slopes and the crossfall
stay. The volumes follow. The inner side, where the toe moves in, stays as it is. A street track, with grooved rails and no sleepers, has no
ballast. The second track of a double section takes that section's sleepers, fastenings and rails, unless it has a
section of its own there. The two beds of a double section meet halfway between the tracks, so no ballast is counted
twice; where the tracks lie so far apart that the beds no longer touch, each has its own slope.

The fastenings show within about 60 m of the camera. The rail's top stays the track's level and the gauge stays the
same, whatever you choose. A design without a section, and an imported track, gets concrete sleepers. The IFC export gives its
sleepers and rails the type and the sizes, and a price item can choose by the type (`track_type`).

## Slopes, benches and ditches

The example sections give their slopes, their ditch and their berms as parameters (`cut_slope`,
`fill_slope`, `ditch_width`, `ditch_depth`, `ditch_slope_in`, `ditch_slope_out`, `berm_every`, `berm_width`,
`topsoil_depth`), so the form above and a region's own values change them; their cross-sections are the same as
before. In a section file of your own (**Edit as text…**):

- The `daylight` rule may have a `left:` and a `right:` block, each with its own `cut` and `fill`. A side
  without a block uses the shared rule. So a cut of `1:1.5` on the left and `1:2` on the right is one file.
- A `cut` may have **benches**: `bench_every_m` (the height of slope between two benches), `bench_width` and
  an optional `bench_slope` (the fall of the bench, level by default). The slope then climbs in steps.
- A `fill` may have a **toe ditch**, `toe_ditch:` with `width`, `depth`, `slope_in` and `slope_out`: dug beyond
  the toe of the embankment, its outer face runs up to the ground. Its cut is counted in the section's cut
  volume.

In the cross-section panel a bench and a berm are drawn as the slope's level steps, and a ditch as its own
link.

## Building the corridor

Select the design and click **Build corridor**. The status line shows how many cross-sections are done; press
the command again (it reads **Stop building** while it runs) to stop. A stopped build changes nothing: the
corridor you had before stays as it was.

When the build is done:

- the 3D view shows the corridor's surfaces: the finished ground and the slopes. The **Corridor** group on the
  Layers panel lists one layer per surface; turn on **Formation** to see the formation under the ballast;
- inside a bridge or a tunnel there are no earthworks, so the surfaces stop at the structure (see
  [Structures](19-structures.md));
- the profile's bands gain a **Volumes** row (see below).

### A stale corridor

After you edit the design, its sections, a parallel track it follows, a structure on it, or the terrain, the
corridor is **stale**: it no longer matches the design. The surfaces turn grey and see-through, and the
**Corridor** group on the Layers panel shows a warning sign. Click **Build corridor** to build it again. Builder
then computes again only the cross-sections the edit changed, and the 3D view fetches only the surface pieces
around them, so a rebuild after a small edit is quick.

To rebuild at once after every edit, tick **Auto rebuild** in the cross-section panel. It is off by default.

### A terrain that is not available

A project can open without one of its terrains: its service cannot be reached, or now gives other heights than
the ones the project was made with. Builder then computes no volumes, because the terrain that is left is not
the one you designed on. The corridor stays stale, the **Volumes** row says *No volumes* and which terrain is
not available, and the **Quantities** panel says which designs are not measured. Structures, placed objects and
cables take no ground from the terrain that is left either, and say so. A new build does not change this. Do one of these, then build the corridor again:

- import the terrain again (chapter 6), which takes the heights the service gives now, so the volumes can change;
- hide the terrain in **Data sources** to compute on the other terrain of the project.

## The cross-section panel

**Cross-section** opens the panel under the Inspector (in the Sandbox style, as a card beside the
Inspector). It shows the cross-section of the selected design at the shared cursor's station: move the pointer
along the profile, or along the track in the 3D or plan view, and the panel follows.

- The ground is brown, each surface has its colour, and the points are dots. Hold the pointer over a point to
  see its code, and over an area, such as the ballast bed, to see its name and its size in m²; of a bed that two
  tracks share, its half and the whole.
- Each track's plane is a dashed blue line through its rail heads: in a canted curve both planes are tilted.
- The spacing to the other track is a dimension above the section.
- The red diamonds are the **daylight** points, where the slopes meet the ground.
- The footer gives the cut and fill areas, the region, the track plane's tilt and, inside a transition, how
  far the transition has gone. Where a value changes along the track, it says which one and what it is here, and how
  far two ballast beds are apart, and whether they part or join there; in a curve it names the shape of the bed.
  Inside a structure it says there are no earthworks.

The mouse wheel steps the station by the corridor's spacing (1 m); **Shift**+wheel steps 100 m. The scale stays
the same from one station to the next, so you can compare them. **Ctrl**+wheel zooms at the pointer, a drag with the middle
mouse button moves the picture, and **Fit** fits the section into the panel again.

Without a corridor the panel says so and offers **Build corridor**.

## The Volumes row

The bands under the profile (see [The profile editor and the plan view](15-profile-and-plan-view.md)) end with
**Volumes**: for every 100 m of the corridor a bar of cut (orange, above the line) and a bar of fill (blue,
below it). The bars are scaled to the largest bar in the stretch shown, so they fill the row wherever you look;
the row says what a full bar stands for ("Bars to … m³"). The line is the **mass haul**: the cut less the fill
from the start of the corridor, on one scale for the whole corridor, labelled with its value at the right edge
of the stretch shown. Under them, the first line gives the corridor's total cut, fill and balance, and the
second the revision it was built at, marked "(stale)" when the corridor is stale. Text that does not fit a
narrow window is left out, never cut off.

Each cubic metre is counted once: the cut runs from the ground without its topsoil down to the bottom of the
sub-ballast, the fill from the ground up to that level, and the layers above it are measured on their own.

A range with no earthworks, such as a bridge, has no bars.

## A gauge outline from a drawing

A structure gauge is an outline across the track, drawn in the same frame as a section: offsets from the track
centre (left positive) and heights above the top of rail, in metres. The gauge clearance check (see
[Checks](17-checks.md#objects-the-gauge-and-clashes)) measures the objects against the outline its rule pack
names. **Import gauge…** turns a drawn outline into such a gauge:

1. Make a rule pack active for the design's mode (see [Checks](17-checks.md)).
2. On the **Review** tab, open the **Checks** group's rule-pack list and choose **Import gauge…**. The entry is
   there only while a rule pack is active.
3. **Outline file** is the drawing: a DXF with the outline as a closed LWPOLYLINE or POLYLINE, or a CSV of
   `offset,height` pairs, one point per line. **Choose…** picks it.
4. **DXF layer** names the layer of the outline. Leave it empty when the drawing has one closed polyline.
5. **Gauge name** is the gauge's name in the pack: lower-case letters, digits and underscores, starting with
   a letter, such as `wide_box`.
6. Tick **Make it the pack's default gauge** for the check to use it in place of the pack's `gauge.default`.
   Untick it to keep the gauge in the pack by its name, for a band or a later edit of the pack.
7. Press **Import**. The rule pack is changed as one step, which **Undo** takes back, and the checks run again.

A built-in example pack is not changed: Builder makes a project copy of it, named "… (project copy)", with the
gauge in it, and the copy takes the example's place as the active pack.

The import is refused, with the reason in the dialog, when the polyline is open, the outline has fewer than three
distinct points, it crosses itself, the drawing is not in metres (the message names the DXF's `$INSUNITS`
value; a drawing without units is read as metres), the drawing holds several closed polylines and no layer is
named, or the pack holds a gauge of that name already.

---

Previous: [Junctions](21-junctions.md) · [Contents](index.md) · Next: [Measuring](23-measure.md)
