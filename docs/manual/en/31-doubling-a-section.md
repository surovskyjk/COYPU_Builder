# 31. Doubling a section of line

[Contents](index.md) · [Česky](../cs/31-doubling-a-section.md)

This chapter is a tutorial. It doubles 4.2 km of a single-track line: a second track 4 m beside the existing
one, a crossover at each end, a turnout with a siding, a station with two platforms, the catenary and the
signals, and a new bridge beside the existing one across a valley. It then puts the work into two construction
stages, prices it, draws it, tries a second variant, computes the runs and checks the result. Each step names
the tool of the app that does it, in the order you would work. Where the app has no tool for a step yet, the
step says so and gives the method the repository's recipe uses.

The steps follow scenario 1 of the repository, a recipe that the backend's command line builds into a project
(see [Backend command-line tools](08-command-line-tools.md)). Its folder in the checkout,
`backend/tests/fixtures/scenarios/scenario_1/`, holds the recipe and a README that gives every station below
and the reason for it. Stations are absolute, in metres, as the recipe writes them: 13 200 m is km 13.200 in a
field that shows kilometres.

## Before you start

Write the scenario's inputs into a folder of your own, outside the checkout. From `<checkout>`:

```powershell
uv run --no-sync --directory backend python -X utf8 ../tools/write_scenario_1_sample.py <folder>
```

It takes two minutes or so. It writes `<folder>/scenario_1/` with the run file (`.coypu`), the ground, the two
items, the WBS template, the price list and the drawing set definition, and `<folder>/scenario_1.coypub`, the
project the recipe builds from them. Open that project at any time to compare your own work with the finished
one. The ground is synthetic: a smooth surface with a valley 12 m deep cut into it under 16 500 to 16 900 m,
where the bridges stand. Everything here is made up for the tutorial; the rules, the prices and the families
are examples, not standards.

## 1. The project and its data

1. **New** (Ctrl+N), **From a COYPU run**, and choose the `.coypu` file in `<folder>/scenario_1/`. The run is
   imported with its trains and stops, a design is derived from its alignment, and the design opens in edit
   mode (see [Starting a design](13-starting-a-design.md)). This is the existing track, **Track 1**. The
   project's coordinate system is EPSG:5514.
2. Import the ground: `<folder>/scenario_1/synthetic_ground.xml`, a LandXML surface, with EPSG:5514 as its
   horizontal system (see [Terrain, imagery and the ground profile](06-terrain-and-imagery.md)).
3. The two items of the recipe, a buffer stop and a platform shelter, are item files of the catalogue
   (`items/*.yaml`). **No tool of the app imports an item file yet**: **Import model…** reads glTF, OBJ and
   IFC models. The recipe reads them with `catalogue.import`, one step per file.
4. On the **Review** tab, in the **Checks** group, choose the example pack of heavy rail. Its limits are the
   ones the platform and catenary rules read in steps 5 and 6 (see [Checks](17-checks.md)).

## 2. The existing line

The existing track is the reference of the new one, so its own inputs come first.

1. Select **Track 1** and set its **Status** to **Existing** in the Inspector (see [History, variants and
   construction stages](14-history-and-variants.md)).
2. Type **70** in its **Line speed** field. It is the highest of 80, 70 and 60 km/h at which every curve the
   second track follows can meet the pack's cant deficiency with a cant its transitions allow.
3. Give the curves their cant in the Inspector, PI by PI (see [Editing an
   alignment](12-editing-an-alignment.md)): PI 4 30 mm, PI 5 5 mm, PI 10 25 mm, PI 11 60 mm and PI 12 65 mm.
   The other curves need none.
4. Adjust PIs 13 and 14, so that every element the second track follows there is 20 m or more. In the
   Inspector, move PI 13 12 mm west and 2 mm south (its **E** and **N**), set its radius to 1 503.3 m, its
   entry transition to a 40.45 m clothoid and its exit transition to none. Move PI 14 27 mm west and 3 mm
   north, with a radius of 526.1 m and clothoids of 41.05 m and 41.85 m. The existing track moves by 10.7 mm
   at most.
5. Lay the bridge grade in the profile (see [The profile editor and the plan
   view](15-profile-and-plan-view.md)). The VPIs at 16 381, 16 501, 16 601, 16 681 and 16 741 m dip into the
   valley. Clear the vertical radius of each in the Inspector, then select each and press **Delete**, the last
   one first: a VPI deleted first would leave the curves of its neighbours overlapping. The VPIs at 16 281.45
   m and 16 841.50 m then join in one straight grade. Give each a vertical radius of 4 000 m.

![The Profile tab of Track 1 at 16 696 m, on the bridge: the rail over the synthetic ground, with its cut and fill](../img/31-profile.png)

6. Place the existing bridge: on the **Construct** tab, **Structure…**, the family *Bridge —
   bridge_beam_spans_max30*, then click the track at 16 640 m and at 16 760 m (see
   [Structures](19-structures.md)). The recipe also gives this deck a reach of 1.975 m towards the second
   track (`deck_left_m`), so that the two decks stay 50 mm apart, and sets the bridge's status to existing.
   **The app has no tool yet for a structure's parameters or its status**: the Inspector's **Structures** list
   shows the kind, the family and the range. The recipe sets the parameter in `structure.place` and the status
   with `entity.set_status`.

## 3. The second track

1. With Track 1 selected, **Parallel track…** on the **Construct** tab (see [Parallel
   tracks](16-parallel-tracks.md)): **Side** left of the direction of travel, **Spacing** 4.0 m, **From
   station** 13 200 and **To station** 17 400. Both ends lie on straights, so the new track starts and ends
   with no curve to offset. The recipe names it **Track 2**; its own stations run from 13 200 m to 17 400.111
   m, and the existing stop at 15 758 m lies at 15 749.015 m on it.
2. The section of Track 1 (see [Sections and earthworks](22-sections-and-earthworks.md)). In the Inspector's
   **Section regions**, make three regions: 13 000 to 13 200 m with *heavy_rail_ballasted_single*, 13 200 to
   17 400 m with *heavy_rail_ballasted_double* and its **Other track** set to Track 2, and 17 400 to 17 600 m
   with the single-track section again. The double-track section sweeps the earthworks of both tracks. Where
   the formation is flat in cut, the recipe deepens the ditch in a sawtooth, from 0.5 m at each high point to
   the depth at each low point, region by region. **A region's own parameter value has no tool yet**: the
   section's parameters in the Inspector change the section for every region that uses it. The recipe gives
   each region its `parameter_overrides`, such as a ditch depth of 0.911 m.
3. Type **70** in the **Line speed** of Track 2 as well.

## 4. The junctions

On the **Junctions** tab (see [Junctions](21-junctions.md)):

1. Choose the family *heavy_rail_crossover_r300_1in9* and click **Crossover**. Click Track 1 at 13 300 m, then
   Track 2: the crossover leads towards rising stations. Place the second one at 17 300 m, leading towards
   falling stations, so its hand is right.
2. Choose *heavy_rail_turnout_r300_1in9* and click **Turnout**. Place it on Track 2 at 15 400 m, before the
   station, its leg leaving to the left.
3. The siding continues from the turnout's diverging leg for 250 m, falling 0.625 m, with a single-track
   section, and ends at the buffer stop. **No tool starts a design from a junction's leg yet**: the recipe
   makes the siding with `design.create`, two PIs and two VPIs, and `continues` naming the leg. Its buffer
   stop is the item of step 1.3, placed at the siding's end with the library's **Place** (see [Library and
   placement](18-library-and-placement.md)).

![The two tracks at the crossover near 13 300 m, with the Junctions tab open](../img/31-crossover.png)

## 5. The station

1. On the **Model** tab, in the **Systems** group, choose **Platform ▾** and **Platform** (see
   [Systems by rule](20-systems.md)).
   With the rule *example_platform*, pick 15 678 to 15 838 m on Track 1, on its right, and place **Platform
   1**. Then 15 669.015 to 15 829.015 m on Track 2, on its left, for **Platform 2**. Both are 160 m long and
   centred on the stop.
2. A shelter stands on each platform at the stop, 3.7 m from the track axis and 0.5 m up: on Track 1 at 15 758
   m on the right, on Track 2 at 15 749.015 m on the left. Place them with the library's **Place**, once the
   shelter item is in the project (step 1.3).

![The station at 15 758 m: Platform 1 and Platform 2 on either side of the two tracks and the masts of the catenary, with the Model tab open](../img/31-station.png)

## 6. The systems

In the same **Systems** group:

1. **Catenary** with *example_catenary* on Track 1 from 13 000 to 17 600 m, on its right, and on Track 2 from
   13 200 to 17 400.111 m, on its left. Set the **mast offset** parameter to 7 m for each, so the masts stand
   clear of the platforms.
2. **Signals** with *example_signals*, with two track ranges: Track 1 from 13 000 to 17 600 m and Track 2 from
   13 200 to 17 400.111 m. The rule puts a signal before the toe of each facing turnout route.

## 7. The new bridge

**Structure…** again, with the same family, on Track 2 from 16 608.837 to 16 789.048 m: the existing bridge's
range on Track 2 and one 30 m span more at each end. A click snaps to the whole metre, so the range the app
gives you ends on whole metres; the recipe places it to the millimetre with `structure.place`, and gives its
deck a reach of 1.975 m towards the existing track (`deck_right_m`), the parameter of step 2.6.

![The two tracks crossing the valley on their bridges, the new one beside the existing one](../img/31-bridges.png)

## 8. The corridors

Select Track 1 and click **Build corridor** (see [Sections and earthworks](22-sections-and-earthworks.md));
then the siding. Build them once every section, junction and structure is in place. The recipe builds Track
1's corridor from 13 000 to 17 600 m only, the range of its sections, at 5 m.

## 9. The construction stages

Open **Stages…** from the Inspector's **Stage** row (see [History, variants and construction
stages](14-history-and-variants.md)) and add **Stage 1** and **Stage 2** with **New…**. The recipe also plans
Stage 1 from 2027-04-01 to 2027-10-31 and Stage 2 from 2027-11-01 to 2028-06-30. **A stage's planned dates
have no tool yet**: the dialog keeps each stage's name and order. The recipe gives the dates in
`stage.create`. Then choose each object's stage in its Inspector: Track 2 and the new bridge in Stage 1; the
crossovers, the turnout, the siding, the buffer stop, the platforms, the shelters, the catenaries and the
signals in Stage 2.

![The Construction stages dialog with Stage 1 and Stage 2 and the number of design objects in each](../img/31-stages.png)

## 10. The WBS, the prices and the drawings

1. On the **Review** tab, in the **Quantities** group, **▾ › Work breakdown…**, then **Apply template ▾** with
   `example_wbs.yaml` (see [Quantities and cost](24-quantities-and-cost.md)).
2. **Price list › Import price list…** with `prices.yaml`. It becomes the active list.
3. On the **Drawings** tab, **Import template…** with `drawing_set.yaml`, then **Generate set…** with that
   definition, the alignment Track 1, and 13 000 to 17 600 m (see [Drawings](25-drawings.md)). The set has 26
   sheets.

## 11. Variant B

1. Open the **Variants** dialog from the status bar and make **New** variant from Base, named **Variant B**,
   with the note *The platforms 200 m towards the bridge, and the new bridge one span longer.*
2. In Variant B, select a platform and change its range in the Inspector's **Systems** section: 15 878 to 16
   038 m on Track 1, 15 869.015 to 16 029.015 m on Track 2.
3. The new bridge ends at 16 819.048 m in Variant B. **A placed structure's range has no tool yet**; deleting
   the bridge and placing it again would make a new bridge, not a longer one. The recipe changes the range
   with `structure.set`.
4. Switch back to Base. **Compare with** in the Variants dialog lists what differs between the two.

![The Variants dialog with Base, the preferred variant, and Variant B with its note](../img/31-variants.png)

## 12. The runs

On the **Animate** tab, **Compute runs** with Track 1 selected, then with Track 2 (see [Playing a train
run](05-kinematic-playback.md)). The recipe gives Track 2's run a stop of its own at 15 749.015 m with a dwell
of 30 s. **A design's own stops have no tool yet**: **Compute runs** takes the stops of the project. The
recipe passes them in `kinematics.compute`.

## 13. The results and the checks

1. Compute the quantities in each variant: **Compute quantities** in the **Quantities** group, in Variant B
   and then in Base.
2. **Run checks**. The result has four warnings, no error and no information, each marked as a condition of
   the existing line: its straights of 16.41 m (PIs 2 to 3) and 4.54 m (PIs 5 to 6) and its arc of 3.51 m at
   PI 5, against 20 m, and the cant deficiency at PI 5, whose short transitions take only 5 mm of cant. The
   second track follows none of them.

The **History** tab lists every step you took, one change each, so Ctrl+Z walks back through the whole
tutorial.

## 14. The exports

- **IFC ▾ › Export IFC…** on the **Model** tab: the Base variant, terrain off, validated (see
  [IFC](26-ifc.md)).
- **Export report…** in the **Quantities** group: CSV and XLSX with the summary, the quantities, the estimate
  and the unpriced codes, and a CSV with the comparison, **Compare with** Variant B.
- **Export…** on the **Drawings** tab: the set as PDF, DXF and SVG.
- **Export BCF…** on the **Review** tab, with **Include open check issues** (see [Review
  topics](27-review-topics.md)).
- **The glTF scene and Track 2 as LandXML have no export in the app yet.** The command line writes both from a
  saved project: `uv run --no-sync --directory backend coypu-builder-backend export <project> --gltf <file>
  --landxml <file> --design <id>`, where `<id>` is the design id of Track 2.

## Reviewing it

Choose the **presentation** look in the view mode menu to see the station under the sun at the project's place
and time (see [Presentation and output](28-presentation-and-output.md)). In VR (see [Reviewing in
VR](30-vr-review.md)), **Walk** on Track 2 at the stop and jump onto Platform 2, then walk to the bridges and
mark the new one with **Markup**: the topic names the new bridge, and in the BCF export its viewpoint selects
the bridge by the same GlobalId the IFC export gives it.

![The station and the two tracks in the presentation look](../img/31-presentation.png)

---

Previous: [Reviewing in VR](30-vr-review.md) · [Contents](index.md) · Next: [A tram line from a blank
project](32-a-tram-line.md)
