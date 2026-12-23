# 32. A tram line from a blank project

[Contents](index.md) · [Česky](../cs/32-a-tram-line.md)

This chapter builds a tram line in a new project, block by block: a double track 1.165 km long with a stop, a
turnout to a branch that crosses the other track, a cross street that both tracks cross, the overhead line, a
trolleybus link with its wires and a service road. Then it stages the work, prices it, draws it and exports it.
The project is the repository's scenario 2, and every value below is the scenario's: coordinates in EPSG:5514
(S-JTSK / Krovak East North), stations in metres. The rules, the families, the sections and the prices it uses are
the shipped examples: round numbers made up for trying Builder, not taken from any standard.

The scenario is also a build recipe, `backend/tests/fixtures/scenarios/scenario_2/recipe.yaml`, which the
command line builds in about a minute (see [Command-line tools](08-command-line-tools.md)). Its folder's
`README.md` gives the reason for each choice. A few of the recipe's steps have no tool in the app yet. Each block
says so where it meets one, and gives the recipe's method; [the last section](#steps-without-a-tool) lists them.

![The plan view of the whole area: the two tram tracks running west to east as an S, the cross street and the branch crossing them near the west end, the trolleybus link to the north-east and the service road to the south](../img/32-plan.png)

| Design | Mode | Length (m) | Start (E, N) | End (E, N) |
|---|---|---|---|---|
| Track 1 | tram | 1165.045 | −745 990.0, −1 025 700.0 | −744 870.0, −1 025 530.0 |
| Track 2 | tram | 1164.804 | −745 989.9, −1 025 697.0 | −744 870.1, −1 025 527.0 |
| Branch | tram | 296.221 | −745 675.3, −1 025 708.4 | −745 605.2, −1 025 429.0 |
| Cross street | trolleybus | 460.000 | −745 659.4, −1 025 805.4 | −745 579.5, −1 025 352.3 |
| Trolleybus link | trolleybus | 622.827 | −745 578.7, −1 025 347.4 | −744 990.0, −1 025 500.0 |
| Service road | service road | 404.948 | −745 659.4, −1 025 805.4 | −745 400.0, −1 026 100.0 |

## Building it from the recipe

To have the finished project at once, build the recipe from `backend/`:

```powershell
uv run coypu-builder-backend build tests/fixtures/scenarios/scenario_2/recipe.yaml -o $env:COYPU_DATA/Projects/scenario_2.coypub
```

The recipe's terrain comes from the ČÚZK DMR 5G service, so the build downloads the sheets that cover the area
the first time; the cache keeps them for the next build. The project's files are written to `exports/` beside
the project. Open the file with **Open** to follow
the chapter in the finished project.

## Block 1: the project and its terrain

1. Press **New** (Ctrl+N) and choose **From a template**, then `tram` (see
   [Starting a design](13-starting-a-design.md)). The project takes EPSG:5514 and the tram template's gauge,
   spacing and curve defaults.
2. Click **Import…** in the **Import** group, choose the online source **ČÚZK DMR 5G**, and in **Settings** set
   **Clip** to **Bounding box**: **Min E** −746 200, **Min N** −1 026 300, **Max E** −744 650, **Max N**
   −1 024 900, with **Download limit** 500 MB. The vertical CRS is EPSG:5705. See
   [Terrain and imagery](06-terrain-and-imagery.md).
3. On the **Review** tab, in the **Checks** group, choose the example pack of the tram mode (see
   [Checks](17-checks.md)). Select a trolleybus design later and choose the trolleybus example pack, and the
   service road's pack for the service road. The rules of the stop, the overhead line and the wires read their
   limits from these packs, so the recipe makes them active here, before anything is placed.

The recipe also brings in a buffer-stop item (`items/buffer_stop_simple.yaml`) and two rules,
`rules/tram_platform.yaml` and `rules/tram_catenary.yaml`: the shipped platform and catenary rules with their
mode set to tram. **No tool:** the library imports glTF models, but not an item file or a rule file. The recipe
uses its `catalogue.import` step with each file.

## Block 2: the tram line

1. On the **Construct** tab, press **Draw design** and click the four points of Track 1 in the plan, west to
   east: (−745 990, −1 025 700), (−745 380, −1 025 720), (−745 080, −1 025 540) and (−744 870, −1 025 530).
   Press Enter, and name the design `Track 1` in the Inspector.
2. In edit mode, select each of the two PIs and set its **Radius** to 200 m and each transition to a clothoid of
   20 m (see [Editing an alignment](12-editing-an-alignment.md)). At the template's 100 m the curve would need
   track widening, which the 10 m transitions are too short for, so the parallel track would be refused there.
3. In the Profile tab, set the first VPI's height to 180.096 m and the second's to 178.935 m (see
   [The profile and the plan view](15-profile-and-plan-view.md)): one grade, 1.2 m above the ground at each end.
4. Press **Parallel track…**, choose the left side, keep the template's 3.0 m, and press **Add**. Name the new
   track `Track 2` (see [Parallel tracks](16-parallel-tracks.md)).
5. In the Inspector's **Section regions** of each track, give the region from 0 to 900 m the section
   `tram_embedded` and the rest `tram_grass`: **Add region**, then **Split at cursor** at 900 m (see
   [Sections and earthworks](22-sections-and-earthworks.md)).

## Block 3: the cross street

The cross street is a trolleybus design from (−745 659.411, −1 025 805.360) to (−745 579.533, −1 025 352.348),
460 m long, crossing the tram line at 81.9°. Its profile runs from 179.893 m to 179.414 m, and its section is
`trolleybus_road`.

**No tool:** **Draw design** draws a design in the project's template, here a tram design. The app cannot draw a
trolleybus design in a tram project. The recipe draws it with `design.create_from_points` and
`template: trolleybus`.

Where each track crosses the street, place a street crossing: on the **Junctions** tab, choose
`tram_street_crossing`, click **Diamond**, and place it on Track 1 at 347 m with the cross street as its second
track, then on Track 2 at 347 m (see [Junctions](21-junctions.md)). Each lays its track's rails over the street's
7.0 m carriageway, 3.535 m either side of the crossing at 81.9°. The street's strip in the 3D view is cut where
the rails lie, 1.269 m either side of each crossing along the street. Cuts closer than 1 m are one, so the two
tracks share one cut here. It is drawn as a paved panel at the rails' head, so the rails show across the whole
street. A street crossing has no switch and no frog, so the junction spacing check leaves it out; it is an error
only where it overlaps another junction on its track. Two streets crossing each other get no junction: the
family's main track must be a tram track, so it refuses a road there with `junction.mode_mismatch`.

![The street crossings up close: Track 1 and Track 2 crossing the cross street, their rails over the paved panel where the street's strip is cut](../img/32-crossing.png)

## Block 4: the street junction

1. On the **Junctions** tab, choose `tram_turnout_r50_1in5`, click **Turnout**, and place it on Track 1 at
   300 m, its leg to the left, facing towards rising stations (see [Junctions](21-junctions.md)). Its diverging
   leg is a track of 14.968 m that the junction makes.
2. The branch continues from the leg's end: a lead of 0.5 m, an arc of R 30 m turning north, and a straight to
   its end 12 m west of the cross street, 296.221 m in all. Its profile runs from the leg's end height to
   179.506 m at 296 m.
   **No tool:** the app has no command that starts a design from a leg's end. The recipe uses `design.create`
   with its PIs, its VPIs and `continues: {leg: $turnout#2, end: end}`, which joins the branch to the leg.
3. Choose `tram_branch_crossing`, click **Diamond**, and place it where the branch crosses Track 2, at Track 2's
   318 m. The two tracks cross at 18.3°, inside the family's 15° to 90°.
4. Give the branch the section `tram_embedded`, and place the buffer stop at its end with **Place** in the
   library (see [Library and placement](18-library-and-placement.md)): at 296.220701 m, a micrometre short of the
   end, since a station is placed within the design.

![The junction from above: the turnout on Track 1, its leg and the branch turning north across Track 2 through the crossing, beside the cross street, and the masts of the overhead line](../img/32-junction.png)

## Block 5: the stop

On the **Model** tab, in the **Systems** group, choose **Platform ▾** and **Platform**, and take the rule `tram_platform` (see
[Systems](20-systems.md)). Pick the range 760 to 820 m on Track 1, choose the right side, and press **Place**.
Do the same on Track 2 with the left side. Each platform is 60 m long, on the outer side of its track.

## Block 6: the overhead line

Click **Catenary**, choose the rule `tram_catenary`, and set its parameter **mast offset** to 6 m, so the
masts stand beyond the platforms. Give it two ranges on Track 1, 0 to 300 m and 380 to 1165 m, on the right.
Place a second one on Track 2, 0 to 290 m and 380 to 1164 m, on the left, and a third on the branch, 40 to
290 m, on the left. The junction and the cross street are left out, so no mast stands between the junction's
tracks or in the street.

![The stop at 790 m from the south: the two platforms on the outer sides of the tracks, the masts of the overhead line behind them](../img/32-stop.png)

## Block 7: the trolleybus link

The link is a trolleybus design from 5 m beyond the cross street's end to (−744 990, −1 025 500), through
(−745 280, −1 025 352.348): one curve of R 150 m with clothoids of 30 m. Its profile runs from 179.408 m to
179.016 m and its section is `trolleybus_road`. It starts at an angle of 80° to the street, not in line with it,
since the spacing check pairs designs of one mode.

**No tool:** as for the cross street, the recipe draws it with `design.create_from_points` and
`template: trolleybus`. In the app, the radius and the transitions are then set as in block 2.

The 3D view draws a road or a trolleybus street as a road: a grey carriageway strip as wide as its section's
carriageway, on its profile, with no rails. A street with no section, and an imported street, take the carriageway
of their mode's section: the project's own section of that mode, else the shipped example, here `trolleybus_road`.
Only a mode with no section that marks its carriageway's edges has a fixed width, 7.0 m for a trolleybus street
and 6.0 m for a service road. Once you build its corridor, the corridor's surfaces replace the strip. The streets
are the **Road** layer of the Layers panel, so you can hide them apart from the tracks.

Click **Trolleybus wires**, choose the rule `example_trolleybus`, and pick the range from 10 m to the link's
end, on the left. At the template's R 50 m the wires' spans would be shorter than the rule's 10 m.

## Block 8: the service road

The service road runs from the cross street's start south to the edge of the area, (−745 400, −1 026 100),
with one curve of R 100 m and clothoids of 20 m, its profile from 179.893 m to 179.925 m. Its section is
`trolleybus_road` with its parameter `lane_width` at 2.25 m for this region only: one carriageway of 4.5 m.

**No tool:** a service-road design cannot be drawn in a tram project either, and a region cannot change a
parameter of its section for itself. The recipe uses `design.create` with `mode: road_service`, its PI and its
VPIs, and `section.assign` with `parameter_overrides: {lane_width: 2.25 m}`. In the app, the nearest is
**Duplicate to edit** on the section and the parameter changed in the copy, which every region using the copy
takes (see [Sections and earthworks](22-sections-and-earthworks.md)).

## The corridors

Select each design in turn and click **Build corridor** (see
[Sections and earthworks](22-sections-and-earthworks.md)). The recipe builds the six corridors after every
section and junction is in place, at a spacing of 5 m. Every formation lies in fill, since each profile runs
1.2 m above the ground at its ends.

![The branch selected: its one grade over the ground in the Profile tab, with the heights, the cut and the fill at the cursor, and its stage, Stage 1, in the Inspector](../img/32-profile.png)

## Block 9: stages, the WBS and the prices

1. Open the Stages dialog from the Inspector's **Stage** row, **Stages…**, and add `Stage 1` and `Stage 2` (see
   [History, variants and construction stages](14-history-and-variants.md)).
   **No tool:** the dialog names a stage but has no dates. The recipe's `stage.create` gives Stage 1 the dates
   2027-04-01 to 2028-03-31 and Stage 2 the dates 2028-04-01 to 2028-10-31, which the IFC export writes as its
   tasks.
2. Select the tram tracks, the branch, the cross street, the four junctions, the buffer stop, the platforms and
   the overhead line, and set their **Stage** to `Stage 1`. Set the link, its wires and the service road to
   `Stage 2`. The cross street is in Stage 1 because the branch runs beside it.
3. On the **Review** tab, open **▾** and **Work breakdown…**, and apply the example template (see
   [Quantities and cost](24-quantities-and-cost.md)).
4. In **Price list**, choose **Import price list…** and read the scenario's `prices.yaml`: the example list with
   three prices added at its end, for the slopes, the ditches and the buffer stop, so no line of the estimate is
   unpriced.
5. Press **Compute quantities**.

The masts, wires and platforms that the rules place take their rule's stage, now and whenever the rule places
them again, so their quantities are in that stage when you group by stage. A mast given a stage of its own
afterwards keeps it until you set the rule's stage again.

![The Estimate tab grouped by stage and by WBS: the rows of Stage 2 and Stage 1 with their items, quantities and units, and the Issues panel beside it](../img/32-estimate.png)

## Drawings

On the **Drawings** tab, **Import template…** reads the scenario's two drawing set definitions:
`drawing_set.yaml`, the tram line's set (a cover sheet, plans at 1:500, profiles at 1:500/50, cross-sections at
1:100 every 50 m, details of the junctions at 1:200 and a schematic, on A1), and `profiles.yaml`, one profile
sheet for each other design. **Generate set…** then makes the set for Track 1 with the first definition, and
for each other design with the second (see [Drawings](25-drawings.md)). The project holds 23 sheets.

Each set numbers its sheets from its own prefix, so the profile sets each start at `P-001`. In the DXF export,
whose layouts take the sheet names, the second and later ones get " (2)" and so on.

![The Sheets page with the tram line's set and the detail sheet of the junction at 1:200: the turnout, the branch turning north across Track 2, and the masts](../img/32-sheet.png)

## Checks and results

Press **Run checks** in the **Checks** group. The final run gives no error and no warning, with the limits
unchanged. The crossing's own tracks cross by design, so the spacing check compares Track 2 with the branch,
and with the turnout's leg the branch continues from, only from where, going away from the crossing, their
spacing reaches the tram pack's 2.8 m or stops growing. Two tracks that ran on too close past that point would
still be an error there.

![The Review tab after the checks: no error, no warning and no info beside Run checks, and an empty list in the Issues panel](../img/32-checks.png)

The recipe's exports, and where the app has them:

- IFC 4.3 without the terrain, with the stages as tasks: **Export IFC…** in the **IFC** menu on the **Model**
  tab (see [IFC](26-ifc.md)). Its validation passes.
- The quantities as CSV and as XLSX: **Export report…** in the Quantities group's **▾** menu.
- The sheets as PDF and as DXF: **Export…** on the **Drawings** tab.
- A glTF model of the area, for viewing elsewhere. **No tool:** the app has no glTF export; the recipe's
  `exports` list has a `gltf` entry with the area's box.

## Steps without a tool

| Step | Where | The recipe's method |
|---|---|---|
| Import an item file or a rule file | block 1 | `catalogue.import` with the file |
| Draw a design in a mode other than the template's | blocks 3, 7 and 8 | `design.create_from_points` with `template`, or `design.create` with `mode` |
| Start a design from a junction leg's end | block 4 | `design.create` with `continues: {leg, end}` |
| Override a section parameter in one region | block 8 | `section.assign` with `parameter_overrides` |
| Give a stage its dates | block 9 | `stage.create` with `planned_start` and `planned_end` |
| Export a glTF model | results | the `gltf` entry of `exports`, with a box |

---

Previous: [Doubling a section of line](31-doubling-a-section.md) · [Contents](index.md) · Next:
[Catalogue packs and layout rules](33-catalogue-packs.md)
