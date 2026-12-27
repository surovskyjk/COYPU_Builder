# T-334 — What drains where: drained areas from the corridor and the ground (backend, client)

**Milestone:** Phase 4, assets and systems. **Depends on:** T-330; T-331 for ditches with a fall. **ADR:** 0033 §4 and §5, 0018, 0009. **Estimate:** L, two workers: A backend, B client.

## Context

**What the user gets:** one click colours the ground by the element that drains it, a table gives each element its square metres by surface and the sum weighted by the runoff
coefficients of their own file, and water that no element collects is shown where it leaves.

## Preconditions

A current corridor for the designs; the bare-ground stack (`TerrainStack.heights_and_source(bare_ground=True)`); the context's buildings, vegetation and water; the jobs of ADR 0013 §8.

## Deliverables

`coypu_design/drainage/areas/` (`corridor.py`, `terrain.py`, `combine.py`), `drainage/case.py` with its schema and one example; `section/1`: the optional member of contract 2; `drainage_rows.py`; methods and handlers;
the client's *Drained areas* layer, dialog and table; `drainage.md`, `sections.md`; the drainage chapter (en, cs); tests and `tests/accuracy/test_drained_areas.py`.

## Contract

1. **In the corridor** (`corridor.py`), by section and side:
   - water on links of the `track` plane falls through to the formation under it; every other link sheds it as it lies;
   - from the higher end of a link to its lower one, on to the next, until a ditch of the network, a `drain` whose trench the line crosses, a channel, or the end of the section; a level link splits in its middle;
   - between two sections the plan area of each strip is that of the surfaces, with the path of its centroid in a curve;
   - a ditch that is not in the network collects nothing: its area is `uncollected`, with the hint to take it in.
2. **Classes.** `ballast`, `formation`, `slope`, `paved`, `roof`, `grass`, `woodland`, `open_ground`, `water`. A section may say `drains_as: {<component or daylight code>: <class>}`; without it a component of the
   `track` plane is `ballast`, a daylight link `slope`, any other the class of its mode (`paved` for roads and street track, else `formation`). Outside the corridor: buildings are `roof`, vegetation areas `woodland` or `grass`, water areas
   `water`, all else `open_ground`. The shipped sections stay as they are where the default is right.
3. **Beyond the daylight** (`terrain.py`): cells of `cell_m` (default 2) over the box around the network's designs, `reach_m` (default 250) wide each side:
   - each cell drains to its steepest lower neighbour of eight; cells without one form basins; basins are joined over their lowest rims by a least spanning tree, and a basin deeper than `hollow_m` (default 0.3) keeps its water;
   - everything in whole-array steps of numpy and scipy. No loop over cells in Python;
   - a path that reaches the daylight line goes on by the section there; one that reaches a ditch, channel, inlet or a culvert's opening ends there. An embankment is a dam because the finished ground is.
   - Refused before any work: more than 6 million cells (`drainage.box_too_large`, with the cell size that would fit).
4. **Drawn areas**: the entity `drainage_area {guid, name, polygon, class: str|"", receiver_id: str|"", note}` with commands `drainage.add_area`, `set_area` and the common delete. It replaces class, receiver or both inside its outline. Where two overlap the
   smaller one holds, and it is said.
5. **`drainage.areas`**, a job keyed by the history position, the corridor builds, the terrain and the parameters of contract 3:

       parts:    ({receiver_id, side, s_from, s_to, class, area_m2, source: section|terrain|drawn, path_m, drop_m, cut_off: bool}, ...)
       totals:   by receiver and class;  weighted: Σ area · coefficient, or null without a case
       rest:     {hollows, uncollected, past_the_box, no_ground}: m² each, the hollows with their place and depth
       box_m2, parameters

   `path_m` and `drop_m` are the longest way of the water to the receiver and its fall. An area whose cells touch the box's or the terrain's edge has `cut_off`.
   `drainage.areas_scene` gives the coloured drape by tiles. After an edit the held result is shown as out of date until it is run again.
6. **The case** `coypu/drainage_case/1`, embedded under the kind `drainage_case`, active by the setting `drainage.case` (kind `sha256`). Its shape is `shared/exchange/drainage/case_1.schema.json`, which COYPU Designer reads too (T-336), and the loader's schema agrees with it; a file the user writes may be refused for an unknown key as well. An empty `rainfall` means that none has been entered. Builder reads only `runoff`:

       schema, name, title, method: str, settings: {name: number|text}, return_period_years,
       rainfall: [{duration_min, intensity_l_s_ha}]   # durations rising
       runoff: {class: 0..1}, roughness: {material, or a link's kind where it has none: n in s/m^(1/3)}, entry_time_min, drain_inflow_l_s_m, sources

   **Where to find rainfall values.** `coypu/rainfall_sources/1`, one catalogue file: `{title, publisher, area, gives, url, note, checked}` for each source, texts in English and Czech. The dialog lists those of the
   project's country first, then the rest. A click opens the page in the system's browser (https addresses of the shipped file only); *Use as the source* writes title, address and date into the case's `sources`. Nothing is fetched and
   no value is shipped. The first entries, to be opened again by whoever builds this:

   | Source | Area | Gives | Address |
   |---|---|---|---|
   | A public web service of 6-hour design rain, to be chosen by whoever builds this | Czech Republic | 6-hour totals for return periods of 2 to 100 years and their course in time | to be looked up |
   | Czech Hydrometeorological Institute | Czech Republic | rainfall records and expert data, on request | `https://www.chmi.cz/` |
   | KOSTRA-DWD-2020, Deutscher Wetterdienst | Germany | heights by duration and return period on a 5 km grid | `https://opendata.dwd.de/climate_environment/CDC/help/landing_pages/doi_landingpage_KOSTRA_DWD_2020-en.html` |
   | Precipitation Frequency Data Server, NOAA | United States and territories | estimates by duration and return period at a point | `https://hdsc.nws.noaa.gov/pfds/` |

   The note says when a source does not give the short durations the rational method needs, as with 6-hour totals.
   One example ships, with round values made up for the file. *Drainage case…* edits it as a form with a table one can paste into, imports and exports the file, and shows sources as every definition does.
7. **Client.** The group gets **Drained areas…** (cell, reach, hollow depth, in plain words) and **Draw an area**. The layer colours by receiver or by class, with outlines and arrows of flow; hollows and uncollected ground have their own pattern. A
   click names the receiver and its square metres. The table has the classes as columns, the weighted sum and *Copy as a table*.

## Invariants

- The parts and the rest add up to the box within 1e-6 of it. Surface models are never used as ground.
- `kernel` and `design` take scipy, which they may use already; no new dependency.
- Nothing computed is stored in the project, so after it is opened there are no areas until they are run. Runs with the same input are identical to the bit, after a save and a reopen too: T-336 tells by this whether a result still fits.

## Acceptance criteria

1. A single and a double track on a straight, in a cut, on a bank, in cant and in a curve of R 300 m: each side's area by class against polygons computed in the test, within 0.1 %.
2. The ground: a tilted plane, a valley, a ridge, a closed bowl shallower and deeper than `hollow_m`, a bank across a slope with and without a culvert: receivers right in every cell away from the divide, areas within one row of cells along it.
3. The seam: refining the cell from 2 m to 1 m changes no element's total on the test hills by more than 2 %.
4. The sum rule on every case above and on scenario 1, with the drawn areas on top.
5. 10 km with a reach of 250 m at 2 m: at most 15 s with the ground queries, 1 GB of memory above the start, a cancel answered in 0.5 s.
6. A result is out of date after an edit of the design, the network, the ground or a drawn area, and only then.
7. The sources: every entry has an https address and both languages; a file with another scheme is refused; the dialog makes no request to the network (tested with the network closed).
8. A capture `drained_areas_1280` (en, cs).

## Out of scope

Rainfall and flow (the case is only stored); infiltration of the ground; finer land use than the context has.

## Verification

The drainage, terrain, section, corridor, settings, definition and accuracy tests, scenario 1, the timing alone, the gates of README, the client's tests of the addon.

## Report back

The areas of scenario 1 with the rest by kind; the timings by step; where the seam was hardest.
