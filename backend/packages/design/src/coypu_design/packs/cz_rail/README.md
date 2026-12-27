# cz_rail: Czech heavy-rail assets for COYPU Builder

A catalogue pack (ADR 0022 §3) of Czech heavy-rail sections, items, assemblies, layout rules and a rule pack,
bundled with the app. **Import pack…** in the Library lists it; importing it copies every definition into the
project.

The cited documents are not included. The pack holds only values and short references to them (the document,
its edition and the article, table, figure or annex). The values were read from the editions the references
name; a designer checks each against the edition in force before relying on it.

Each file keeps its values' sources in its `sources:` map (ADR 0030), by parameter or limit. An entry marked
`typical: true` is a value that no cited source gives; its note says why and what was used. The app shows the
source of a parameter in the section regions panel and in the Inspector of a placed item or assembly, of a
limit in **Pack details…** of the Checks panel, and of the limit an issue breaks under the issue.

## What is in it

| File | Format | What it is |
|---|---|---|
| `sections/cz_hr_single_60e2_b91s1.yaml` | `coypu/section/1` | Single track, 60 E2 on B 91S/1, spacing „u“ 600 mm, open line |
| `sections/cz_hr_single_49e1_b91s2.yaml` | `coypu/section/1` | Single track, 49 E1 on B 91S/2, „u“ 600 mm |
| `sections/cz_hr_single_49e1_sb8.yaml` | `coypu/section/1` | Single track, 49 E1 on SB 8 (ribbed baseplates), „c“ 667 mm |
| `sections/cz_hr_single_49e1_b03.yaml` | `coypu/section/1` | Single track, 49 E1 on B 03, „c“ 667 mm |
| `sections/cz_hr_double_60e2_b91s1.yaml` | `coypu/section/1` | Double track, 60 E2 on B 91S/1, 4.0 m spacing (role `other_track`) |
| `sections/cz_hr_double_49e1_b91s2.yaml` | `coypu/section/1` | Double track, 49 E1 on B 91S/2 |
| `sections/cz_hr_station_platform550_60e2_b91s1.yaml` | `coypu/section/1` | Main station track with a 550 mm side platform on the right |
| `sections/cz_hr_station_platform760_60e2_b91s1.yaml` | `coypu/section/1` | The same with a 760 mm platform |
| `items/cz_platform_slab.yaml` | `coypu/item/1` | Platform body the platform rule sweeps (one extrusion) |
| `items/cz_platform_canopy.yaml` | `coypu/item/1` | Canopy placeholder (three columns and a roof), placed by hand |
| `items/cz_platform_shelter.yaml` | `coypu/item/1` | Glazed platform shelter with a bench and a timetable |
| `items/cz_platform_railing.yaml` | `coypu/item/1` | One bay of a 1.1 m railing at a subway, a ramp or the back of a platform |
| `items/cz_tactile_strip.yaml` | `coypu/item/1` | Guiding line with a warning function (vodicí linie), its yellow part beside the safety strip |
| `items/cz_buffer_stop.yaml` | `coypu/item/1` | Fixed buffer stop with the blue diamond that forbids shunting |
| `items/cz_lighting_column.yaml` | `coypu/item/1` | Lighting column of three stages with one arm |
| `items/cz_signal_block_mast.yaml` | `coypu/item/1` | Automatic block signal (oddílové návěstidlo autobloku) |
| `items/cz_signal_crossing_driver.yaml` | `coypu/item/1` | Crossing sign for the driver (přejezdník) |
| `items/cz_signal_distant_mast.yaml` | `coypu/item/1` | Separate distant signal (samostatná předvěst) |
| `items/cz_signal_exit_mast.yaml` | `coypu/item/1` | Exit or route signal (odjezdové, cestové návěstidlo) |
| `items/cz_signal_main_mast.yaml` | `coypu/item/1` | Entry signal (vjezdové návěstidlo) |
| `items/cz_signal_repeater_mast.yaml` | `coypu/item/1` | Repeating distant signal (opakovací předvěst) |
| `items/cz_signal_shunting_dwarf.yaml` | `coypu/item/1` | Dwarf shunting signal (trpasličí seřaďovací návěstidlo) |
| `items/cz_signal_shunting_mast.yaml` | `coypu/item/1` | Shunting signal (seřaďovací návěstidlo) on a mast |
| `items/cz_cross_board.yaml` | `coypu/item/1` | Board with a cross (tabulka s křížem) |
| `items/cz_distance_board_block.yaml` | `coypu/item/1` | Distance board to a distant signal of a block or covering signal |
| `items/cz_distance_board_distant.yaml` | `coypu/item/1` | Distance board to a distant signal of an entry, route or exit signal |
| `items/cz_distance_board_main.yaml` | `coypu/item/1` | Distance board to a main signal (vzdálenostní upozorňovadlo) |
| `items/cz_distant_board.yaml` | `coypu/item/1` | Board at a separate distant signal of an entry, route or exit signal (stanoviště samostatné předvěsti) |
| `items/cz_distant_board_block.yaml` | `coypu/item/1` | Board at a separate distant signal of a block or covering signal |
| `items/cz_etcs_end_board.yaml` | `coypu/item/1` | End of the train control area (konec oblasti ETCS) |
| `items/cz_etcs_location_marker.yaml` | `coypu/item/1` | Train control location marker (lokalizační značka ETCS) |
| `items/cz_etcs_start_board.yaml` | `coypu/item/1` | Start of the train control area (začátek oblasti ETCS) |
| `items/cz_etcs_stop_marker.yaml` | `coypu/item/1` | Train control stop marker (stop značka ETCS) |
| `items/cz_exit_sign.yaml` | `coypu/item/1` | Exit sign (východ) |
| `items/cz_fouling_point_marker.yaml` | `coypu/item/1` | Fouling point marker (námezník) |
| `items/cz_gradient_board.yaml` | `coypu/item/1` | Gradient sign (sklonovník) |
| `items/cz_hectometre_stone.yaml` | `coypu/item/1` | Concrete hectometre post (hektometrovník) |
| `items/cz_insulated_section_limit.yaml` | `coypu/item/1` | Limit of an insulated section (hranice izolovaného úseku) |
| `items/cz_kilometre_stone.yaml` | `coypu/item/1` | Concrete kilometre post (kilometrovník) |
| `items/cz_km_post.yaml` | `coypu/item/1` | Kilometre post (staničník) |
| `items/cz_no_shunting_board.yaml` | `coypu/item/1` | Shunting prohibited (posun zakázán) |
| `items/cz_ohl_end.yaml` | `coypu/item/1` | No overhead line in any direction (úsek bez trolejového vedení) |
| `items/cz_ohl_lower.yaml` | `coypu/item/1` | Lower the pantograph (stáhněte sběrač) |
| `items/cz_ohl_lower_ahead.yaml` | `coypu/item/1` | Expect to lower the pantograph (připravte se ke stažení sběrače) |
| `items/cz_ohl_power_off.yaml` | `coypu/item/1` | Switch the power off (vypněte proud) |
| `items/cz_ohl_power_off_ahead.yaml` | `coypu/item/1` | Expect power off (připravte se k vypnutí proudu) |
| `items/cz_ohl_power_on.yaml` | `coypu/item/1` | Switch the power on (zapněte proud) |
| `items/cz_ohl_raise.yaml` | `coypu/item/1` | Raise the pantograph (zdvihněte sběrač) |
| `items/cz_platform_end_board.yaml` | `coypu/item/1` | End of the platform (konec nástupiště) |
| `items/cz_sector_board.yaml` | `coypu/item/1` | Platform sector (sektor nástupiště) |
| `items/cz_shunting_limit.yaml` | `coypu/item/1` | Shunting limit (označník) |
| `items/cz_speed_board.yaml` | `coypu/item/1` | Speed board N (rychlostník N) |
| `items/cz_speed_board_bars.yaml` | `coypu/item/1` | Speed board N with a black bar at each side (rychlostník N s pruhy) |
| `items/cz_speed_board_ns.yaml` | `coypu/item/1` | Speed board NS (rychlostník NS) |
| `items/cz_speed_warning_board.yaml` | `coypu/item/1` | Advance speed board (předvěstník) |
| `items/cz_station_name_board.yaml` | `coypu/item/1` | Station name board (tabule s názvem stanice) |
| `items/cz_station_name_board_new.yaml` | `coypu/item/1` | Station name board, design of 2025: the name above a darker blue strip with a second text, on both faces, between two posts on a platform |
| `items/cz_station_name_board_old.yaml` | `coypu/item/1` | Station name board, older design (starší provedení) |
| `items/cz_stop_approach_board.yaml` | `coypu/item/1` | The train nears a stop (vlak se blíží k zastávce) |
| `items/cz_stop_board.yaml` | `coypu/item/1` | Stop board (Stůj) |
| `items/cz_stop_post.yaml` | `coypu/item/1` | Stop post (sloupek zastávky) |
| `items/cz_stopping_place_board.yaml` | `coypu/item/1` | Stopping place (místo zastavení) |
| `items/cz_temporary_speed_end.yaml` | `coypu/item/1` | End of a temporary speed restriction (konec pomalé jízdy) |
| `items/cz_temporary_speed_start.yaml` | `coypu/item/1` | Start of a temporary speed restriction (začátek pomalé jízdy) |
| `items/cz_temporary_speed_warning.yaml` | `coypu/item/1` | Warning of a temporary speed restriction (předvěstní štít) |
| `items/cz_track_number.yaml` | `coypu/item/1` | Track number (číslo koleje) |
| `items/cz_trapezoid_board.yaml` | `coypu/item/1` | Trapezoid board (lichoběžníková tabulka), the limit of a station on a line with simplified operation |
| `items/cz_whistle_post.yaml` | `coypu/item/1` | Whistle post (výstražný kolík, Pískejte) |
| `items/cz_crossing_cross.yaml` | `coypu/item/1` | Warning cross A 32a on its post, one track |
| `items/cz_crossing_cross_multi.yaml` | `coypu/item/1` | Warning cross A 32b, two tracks or more |
| `items/cz_crossing_light.yaml` | `coypu/item/1` | Light box of a level crossing (výstražník) |
| `items/cz_crossing_barrier_arm.yaml` | `coypu/item/1` | Barrier arm; it moves in playback |
| `items/cz_crossing_board_240.yaml` | `coypu/item/1` | Distance board A 31a, 240 m |
| `items/cz_crossing_board_160.yaml` | `coypu/item/1` | Distance board A 31b, 160 m |
| `items/cz_crossing_board_80.yaml` | `coypu/item/1` | Distance board A 31c, 80 m |
| `items/cz_crossing_cabinet.yaml` | `coypu/item/1` | Technology house of a level crossing |
| `items/cz_ocl_foundation.yaml` | `coypu/item/1` | Block foundation of an overhead-line mast |
| `items/cz_ocl_mast.yaml` | `coypu/item/1` | Steel H mast with a cantilever bracket |
| `items/cz_ocl_cantilever.yaml` | `coypu/item/1` | Cantilever with two tubes and insulators |
| `items/cz_contact_wire.yaml` | `coypu/item/1` | One span of contact wire (placed by the catenary rule) |
| `items/cz_ocl_portal_beam.yaml` | `coypu/item/1` | Cross beam of a two-track portal |
| `items/cz_ocl_dropper.yaml` | `coypu/item/1` | Hanger from a portal beam to the contact wire |
| `assemblies/cz_ocl_mast_cantilever.yaml` | `coypu/assembly/1` | Foundation, mast and cantilever: the catenary rule's support, its arm as long as the mast's offset and the wire's stagger ask |
| `assemblies/cz_ocl_portal_two_track.yaml` | `coypu/assembly/1` | Portal over two tracks: two masts, a beam, two hangers |
| `layouts/cz_platform.yaml` | `coypu/layout/1` | Platform by rule (edge and height from the rule pack) |
| `layouts/cz_platform_furniture.yaml` | `coypu/layout/1` | Furniture of a platform by rule, clear of the safety strip and the guiding line |
| `layouts/cz_catenary.yaml` | `coypu/layout/1` | Masts and contact wire by the span rule |
| `layouts/cz_level_crossing.yaml` | `coypu/layout/1` | A whole level crossing by rule |
| `layouts/cz_line_signs.yaml` | `coypu/layout/1` | Speed boards, advance speed boards and station names by rule |
| `layouts/cz_signals_main.yaml` | `coypu/layout/1` | Main signals before facing turnouts |
| `layouts/cz_signals_shunting.yaml` | `coypu/layout/1` | Dwarf shunting signals before facing turnouts |
| `rules/cz_heavy_rail.yaml` | `coypu/rules/1` | Rule pack: the limits the sources give, the layout rules' limits and the recording envelopes |
| `cz_rail_library.recipe.yaml` | `coypu/build/1` | Builds a project holding every item, assembly and layout rule, the pack active |

### The sections

Each section has the rails, the sleepers (end points only), the ballast bed, the formation (PTŽS, the top of the
sub-ballast) with its one-sided 5 % cross-fall, the cess on the formation, the sub-ballast layer down to the earth
formation, a walkable cable trough in the right-hand cess (not in the station sections), and the earthworks: a
trapezoidal cut ditch, the cut slope, and a fill slope that breaks 6 m below the formation edge onto a flatter
slope. The trough's outline is not counted in the sub-ballast. Areas: `ballast`, `sub_ballast`, `cable_trough` or `platform`; quantities per region: rail length and
mass, sleeper count and mass, trough or platform length.

Each section also names the generic types its track is drawn with: a one-piece concrete sleeper, the heavy rail profile for
60 E2 and the medium one for 49 E1 with the profile's own height and head width, and the tension clamp for W 14 or the plate and
clamps for the ribbed baseplates of SB 8. The rail's foot width and the sleeper's width are typical values that only shape the
drawing.

- **Single track** (`fall: 1` falls to the right, `-1` to the left; in a curve and its transition `fall_here`
  turns the fall inward). The formation edges start from 3.0 m on the high side and 3.2 m on the low side and
  are widened in steps of 0.05 m until the cess between the ballast toe and the edge is at least 0.55 m and the
  cable trough fits, both for a track with no cant. The cant tilts the bed and not the formation, so the outer toe
  moves out along the formation, and the edge, the ditch and the trough move out by as much: the cess beside the outer
  toe keeps the width it has on a straight at any cant, and a formation edge of 3.0 m becomes about 3.5 m at 150 mm. The
  inner side stays as it is. This keeping of the width is COYPU Builder's choice, not a value of the sources.
  On a straight both stay at 3.0 m and 3.2 m (6.20 m in all): the low-side toe lies 2.62 m from the axis.
- **Double track.** Assign it to one track and bind `other_track` to the other one, on either side: the spacing is
  that of the bound track, and `track_spacing` = 4.0 m is what the check compares it with. The cable trough stays in
  the outer cess of the track the section is assigned to. The ballast is one bed up to a spacing of 5.5 m
  (`common_bed_to`, typical) and two beyond it, each with its own slope; `bed_split` sets it freely between 0 (one bed) and
  1 (two), also gradually along the track. In cant the higher bed runs down at 1:1.25 onto the lower one between the
  tracks. Where the other track is missing, one track is laid. Each track's formation falls outward from the ridge midway
  between them; the outer edges are 3.2 m from the outer axes, widened as above if needed, and in a canted curve as
  on a single track.
- **The bed in a curve.** With `welded_rail` 1 (the packs' value; 0 is jointed track) the crown is 50 mm wider on the outer
  side below `radius_basic`, and its edge also 100 mm higher below `radius_widened`, rising from the sleeper's end. The local radius
  decides, in a transition too, for each track of a double section its own, and each change of shape is spread over `bed_run_out` = 5 m (typical). In cant the outer crown goes on
  in the track's plane and the inner one, beyond the sleeper's end, lies level; jointed track is level on both sides. The
  slopes keep 1:1.25 against the level. Steel Y sleepers take neither. The path, the ditch and the trough move out with a wider bed.
  The radii are those of each section's own sleeper, rail and spacing; steel Y sleepers have 150 m alone, without anchors:

  | Section | Basic | Widened | Raised, no anchors | Anchor on every 3rd | every 2nd | every sleeper |
  |---|---|---|---|---|---|---|
  | `cz_hr_double_49e1_b91s2` | 410 m | 360 m | 240 m | 210 m | 190 m | 160 m |
  | `cz_hr_double_60e2_b91s1` | 480 m | 430 m | 290 m | 240 m | 220 m | 190 m |
  | `cz_hr_single_49e1_b03` | 600 m | 500 m | 400 m | 330 m | 290 m | 230 m |
  | `cz_hr_single_49e1_b91s2` | 410 m | 360 m | 240 m | 210 m | 190 m | 160 m |
  | `cz_hr_single_49e1_sb8` | 500 m | 450 m | 320 m | 260 m | 240 m | 190 m |
  | `cz_hr_single_60e2_b91s1` | 480 m | 430 m | 290 m | 240 m | 220 m | 190 m |
  | `cz_hr_station_platform550_60e2_b91s1` | 480 m | 430 m | 290 m | 240 m | 220 m | 190 m |
  | `cz_hr_station_platform760_60e2_b91s1` | 480 m | 430 m | 290 m | 240 m | 220 m | 190 m |

  The check `track.welded_radius` reports a curve below them. The station sections do this on the open side only; the
  platform's side is as it was.
- **Station track with a platform.** The platform is on the right, its edge 1.69 m from the axis and 550 mm or
  760 mm above the rail top in the track plane; the formation falls left at 5 % and runs under the platform to
  its back, where the earthworks start. Use either this section (the platform as part of the corridor) or the
  layout rule `cz_platform` (the platform as an object, which the gauge and clash checks see), not both.

### The signs and the signals

Each sign is one item: a grey sheet on a 60 mm post (or the posts of a name board) with its face built up in layers of
2 mm: border, field, symbol and letters. The number, the letter or the name is a **text parameter**, so the Inspector
changes it on a placed sign. Every face looks against the item's +x: a sign placed at a station with no turn faces a
train that runs with rising stations; turn it by 180° for the other direction and a name board by 90°.

- **Marks.** A distance board shows one to four stripes or one to three triangles by its text `marks`, a temporary speed
  board an orange border by `border`, a kilometre post a yellow or striped plate by `plate`.
- **Direction.** `direction` is 1 or -1: a gradient sign's point up or down, an arrow to the left or to the right.
- **Signals.** The text `aspect` names what the lamps show, and the item's `aspects` list the names it takes: `stop`,
  `clear`, `caution`, `speed_40_clear`, `speed_40_caution`, `call_on` and `off` on an entry signal. A flashing lamp is
  drawn lit. The lamps stand from the top in the order yellow, green, red, white, yellow. The band on the mast tells the
  signals apart: equal red and white stripes on an entry signal, white ones half as high on an exit or route signal,
  plain white on an automatic block signal, blue and white on a shunting signal, black and white on the crossing sign
  for the driver.
- **Where they stand.** Distant signals, advance speed boards and crossing signs stand at least the braking distance
  before what they announce: 400 m up to 60 km/h, 700 m up to 100 km/h and 1 000 m up to 160 km/h; an advance speed
  board at least 300 m up to 60 km/h (Vyhl. 173/1995 Sb., příloha č. 1). Distance boards stand 75 m apart up to 60 km/h
  and 100 m above.

### The rule pack and its gauges

`rules/cz_heavy_rail.yaml` holds the cant, cant deficiency, track spacing, slope, formation and drainage limits,
the limits the layout rules read, and five recording envelopes (evidenční prostor) of SŽ S11 čl. 5 as gauges,
read off the dimensioned drawings of its Přílohy A to E: `ep_2_2_45` (EP 2,2 over the lower part EP 45, the
`gauge.default` of čl. 5(2)), `ep_2_2_gic3`, `ep_2_5_45`, `ep_2_5_gic3` (the lines of čl. 5(4)) and `ep_3_0`.
Their points are metres from the track centre and above the top of rail. A recording envelope is the space in
which S11 has obstacles recorded, wider than a structure gauge: a platform edge or a dwarf signal stands inside
it, so the gauge check reports those as issues to assess. The gradient of the open line, the cant ramps and the
vertical curves are not in the pack, so the checks that read them report "not checked".

The building rules (T-285) come from Vyhl. 177/1995 Sb. where it gives a number, and an issue against one of them is
an error. The others are typical values, read from secondary sources or from the decree's former wording, and an
issue against one is a warning.

| Building rule | Value | Source | An issue is |
|---|---|---|---|
| Radius up to 50 km/h; above | 190 m; 300 m | Vyhl. 177/1995 Sb., § 13(2) and (4) | an error |
| Radius of a siding (category) | 190 m | § 13(5) | an error |
| Radius in a station; along a platform; along one up to 100 m | 600 m; 600 m; 300 m | § 13(2) to (4) | an error |
| Gradient in a station | 1 ‰ | § 13(8) | an error |
| Track spacing in a station | 4.75 m (a new station needs 5 m) | § 11(2) b) | an error |
| Platform height | at least 0.55 m | § 16(4) | an error |
| Platform edge from the axis, straight; curve | 1.67 m; 1.68 m | ČSN 73 4959, from secondary sources | a warning |
| Ballast under a concrete sleeper; a timber one | 0.35 m; 0.30 m (siding 0.25 m; 0.20 m) | § 18(5) | an error |
| Ballast crown | 3.4 m | § 18(7) | an error |
| Free space beside the track, up to 3.05 m | 2.5 m, in a station 3.0 m | § 11(6) and (7), former wording | a warning |
| Buffer stop at a free end | within 5 m | typical | a warning |
| Level crossing: greatest line speed | 160 km/h | § 17(5) | an error |
| Level crossing with crosses only: greatest line speed | 60 km/h | § 4(1) and (2) | an error |
| Level crossing: angle, road width, road gradient within 4 m | 75°, 5 m, 3 % | ČSN 73 6380, from secondary sources | a warning |
| Level crossing: equipment from the axis | 4 m | ČSN 73 6380 and ČSN 34 2650, from secondary sources | a warning |

## How to import it

1. In the Library, choose **Import pack…**, then **Bundled ▾** beside **Choose…**, and pick **CZ heavy rail
   (cz_rail)** (or **Choose…** for a copy in a folder). The dialog lists what the pack holds and any conflict
   with the project's definitions.
2. Tick **Make its rule packs active** to make `CZ heavy rail` the active pack for heavy rail; the layout rules
   read their limits from it.
3. The sections appear in the section list of **Section regions**, the items and assemblies in the Library, and
   the layout rules in the **Systems** dialogs.
4. Place the platform, the catenary and the signals by rule (Construct, Systems), choosing side right for a
   signal (left for the left track of a double-track line); the canopy, the portal and the kilometre posts by
   hand (Place).

The recipe `cz_rail_library.recipe.yaml` builds the same library into a new project from the backend folder:
`uv run coypu-builder-backend build <pack>/cz_rail_library.recipe.yaml -o <folder>/cz_rail_library.coypub`.

## Where the values come from

| Values | Source |
|---|---|
| Rail profiles 60 E2, 49 E1 (height, head width, mass per metre) | SŽDC S3 díl IV, Tab. 4 |
| Fastening W 14 with the pads WU 7 / WS 7 | SŽDC S3 díl VII, Tab. 9 |
| Sleepers B 91S/1, B 91S/2, SB 8, B 03 (length, mass, use) | Učební texty pro kurz mistrů tratí (2025), kap. 4.3.2 |
| Sleeper spacing „u“ 600 mm, „c“ 667 mm (continuous welded rail) | SŽDC S3 díl XI, Tab. 2; S3 díl VII, Tab. 15 |
| Ballast under the sleeper 350 / 300 / 250 mm (+50 mm with mats) | SŽDC S3 díl X, čl. 38 and 39 |
| Ballast crown 1 700 mm from the axis | SŽ S3 (účinnost 2027), čl. 132(3); SŽDC S3 díl X, Obr. 10 |
| The bed in a curve: outer crown 1 750 mm, its edge 100 mm higher; the inner crown level in cant | SŽ S3/2 (2024, změna č. 1), čl. 7, Obr. 1 and 2 |
| Least radius of each bed and with sleeper anchors | SŽ S3/2 (2024, změna č. 1), čl. 8, Tab. 1 to 3 |
| Ballast bed slopes 1:1.25 | SŽDC S3 díl X, čl. 44, Obr. 4 to 11 |
| Formation widths 3.0 / 3.2 m (6.20 m), 3.2 m for double track, cess 550 / 400 mm, cross-fall 5 / 4 / 3 % | KTD Ž1, čl. 2.2, 2.2.2, 2.3 |
| The cross-fall turned inward in a curve | KTD Ž1 (2025), čl. 2.3.1 |
| Walkable structures 0.10 m clear of the ballast toe; mast foundation's front edge on the formation edge | KTD Ž1, čl. 2.6 and 2.5 |
| Horizontal formation 6 m (single track) | Vyhl. 177/1995 Sb., § 14(3) |
| Earth formation cross-fall 5 %; sub-ballast 0.20 to 0.30 m (at least 0.20 m) | SŽ S4, čl. 20(1); Příloha 8; Příloha 14 čl. 13 |
| Cables at least 2.35 m from the axis (2.2 m in stations), none between platform and track | SŽ S4, čl. 16(4) d) and e) |
| Cut slopes 1:1.25 to 1:1.75 (non-cohesive), 1:1.75 to 1:2.5 (cohesive); fills up to 6 m 1:1.25 to 1:1.75 (non-cohesive), 1:2 to 1:2.5 (cohesive) | KTD Ž2 |
| Broken fill slopes above 6.00 m, in tiers of 4.00 to 6.00 m, the steepest at the top | KTD Ž2 (ČD Ž 2.11), čl. 44 to 47 |
| Ditch: trapezoidal, sides 1:1.5, bottom at least 0.40 m wide, at least 0.35 m below a sloped formation's edge and 0.15 m below the earth formation's edge; unpaved fall 4 to 25 ‰ | KTD Ž3 (ČD Ž 3.11), čl. 12 to 15 |
| Topsoil on slopes 0.10 to 0.15 m; vegetated slopes at most 1:1.25 | KTD Ž5, čl. 14 |
| Track spacing 4 000 mm open line, 5 000 mm stations | Vyhl. 177/1995 Sb., § 11(2) |
| A guiding line on platforms; a shelter or a waiting area at a stop | Vyhl. 177/1995 Sb., § 16(1) and § 21 |
| Guiding line 400 mm wide, its contrast part 150 mm | guidance for blind passengers on platforms |
| Fouling point marker 1 000 × 200 × 140 mm | a manufacturer's data sheet |
| Platform height 550 mm; side ramps 1 100 mm at 1 725 mm | Vyhl. 177/1995 Sb., § 16(4) and (5) |
| Platform edge 1 670 mm minimum, 1 690 mm recommended; in-service tolerance −0 / +50 mm | Učební texty pro kurz mistrů tratí (2025), kap. 12.2.7; SŽ S11, čl. 9(2) |
| Objects beyond 2 500 mm from the axis; signs between tracks below 759 mm and beyond 1 700 mm | Učební texty pro kurz mistrů tratí (2025), kap. 12.2.7 |
| Sign posts of galvanised steel tube 60 mm (70 mm for larger boards) on a precast footing | Učební texty pro kurz mistrů tratí (2025), kap. 11.3 and 11.4 |
| Side of fixed signals; kilometre posts (staničníky) | SŽ D1, čl. 79(1) and čl. 156 |
| Shape, colours and meaning of the line signs, the signs for electric traction and the crossing sign for the driver | Vyhl. 173/1995 Sb., příloha č. 1 |
| Order of the lamps, mast bands, labels and aspects of the light signals | ČD D1 (1997); check against the edition in force |
| Train control markers | EN 16494 |
| Platform height the station boards stand on | Vyhl. 177/1995 Sb., § 16(4) |
| Contact wire heights 5.0 / 5.3 / 5.5 / 6.0 m (5.3 m on high-speed lines); mast axis at least 3.25 m from the track axis on high-speed lines | SŽ S11, čl. 12 Tab. 1, čl. 25(1) and 25(2) |
| Recording envelopes EP 2,2, EP 2,5, EP 3,0 and the lower parts EP 45 and GIC3; which applies where | SŽ S11 ve znění Opravy 1 (2022), čl. 5, Přílohy A to E |
| Cant 150 mm (Dlim), 160 mm (Dmax); platforms 60 / 110 mm; cant deficiency 100 mm | Učební texty pro kurz mistrů tratí (2025), kap. 8.2 (after ČSN 73 6360-1) |
| Platform height 760 mm (gauge zones for 550 and 760 mm platforms) | EN 15273-3:2025, Annex G |
| Warning crosses A 32a and A 32b, distance boards A 31a, b and c at 240, 160 and 80 m, the warning sign above the first | Vyhl. 294/2015 Sb. |

## Typical values

| Value | Used | Why |
|---|---|---|
| Sleeper height under the rail seat | 0.22 m | S3 díl V refers to SR 103/3(S), not among the sources |
| SB 8 baseplate and pad under the rail foot | 30 mm | not given |
| Rail pad thickness | 7 mm | read from the pad's type name (WU 7, WS 7), not stated |
| Cable trough width and depth | 0.40 m, 0.25 m | the trough types are in VL Ž18 |
| Topsoil stripping depth | 0.15 m | KTD Ž5 gives the layer spread on slopes |
| Fill slope below the break | 1:1.75 | KTD Ž2 leaves it to a stability calculation |
| Clear distance of a level crossing's equipment from the outer track | 4.0 m | ČSN 73 6380 is not among the sources |
| Light box, lamp and cross heights, barrier stripes, technology house | see the items | no source read gives them |
| Platform width | 3.0 m | ČSN 73 4959 and VL Ž8 are not among the sources |
| Edge offset of a 760 mm platform | 1.69 m (the 550 mm value) | no source read gives it |
| Canopy, signal, kilometre-post and overhead-line sizes | as in each file | the sources give look, side and clearances only |
| Board sizes: speed boards 700 × 500 mm and 320 × 1070 mm, gradient sign 400 × 500 mm, advance speed board 700 mm | as named | public supply lists, not a rule |
| Mast band 1 m × 115 mm, triangles of 330 mm, name board 600 mm with 360 mm letters | as named | read in public extracts of TNŽ 34 2605 and of the norm on station names, not in the documents |
| Height of the boards | 0.6 m (speed), 1.2 to 2.2 m (others) | low speed boards are measured on site; no general rule was found |
| Paint shades | the app's palette | the RAL shades are named in extracts only: white 9010, black 9005, blue 5010, yellow 1003 |
| Safety strip at the platform's edge | 0.8 m (up to 160 km/h) | seen in an excerpt; 1.3 m above that, up to 200 km/h |
| Shelter size; the spacing and distances of platform furniture | 4.0 × 1.6 × 2.5 m; as in the layout rule | ČSN 73 4959 is not among the sources |
| Buffer height and spacing of a buffer stop | 1.05 m, 1.75 m | one operator's rule, seen in an excerpt |
| Track spacing at a fouling point marker | 3.75 m | seen in an excerpt |
| Railing height at subways and ramps | 1.1 m | seen in an excerpt |
| Lighting column stages, door, reach | 159 / 114 / 89 mm, 85 × 400 mm from 0.6 m up, 1.5 m | makers' catalogues, seen in excerpts |
| Contact wire height (nominal) | 5.5 m | ČSN 34 1530 ed. 2 and ČSN EN 50119 ed. 2 are not among the sources |
| Mast offset | 3.6 m | from KTD Ž1 čl. 2.5 with a typical 0.8 m foundation |
| Catenary stagger, offset, spans | 0.3 m, 0.4 m, 20 to 60 m | not given |
| Signal before the toe of a facing turnout | 50 m | not given |
| Advance speed board before its speed board; steps of the speed | 700 m; 10 km/h | not given |
| Clearance kept from the recording envelope | 0 m | no margin is given beyond the envelope |
| The spacing check's search radius, the clash tolerance | 10 m, 0.01 m | app settings, not rule values |

## Open points

- **Signs the sources describe differently.** The warning shield of a temporary speed restriction stands on its side here
  (older rules let it stand on its point); the gradient sign has the gradient above the length on a fall too; the board
  with a cross is a hexagon; the blue of a station name board is given in two shades.
- **The 3.2 m side.** KTD Ž1 čl. 2.2 gives 3.0 m and 3.2 m for a new single track without naming the side; the
  pack puts 3.2 m on the low side.
- **Cable trough.** S4 čl. 16(4) d) asks 2.35 m from the axis; the ballast toe already lies beyond it here, so the
  trough starts 0.10 m outside the toe.
- **The cross-fall in a curve.** KTD Ž1 čl. 2.3.1 turns the cross-fall over the transition (or over 25 to 50 m
  between cross-sections, at least 10 m). The single-track sections turn it where the transition starts, since a
  section reads only the curve's side, not where the station lies along the transition. The double-track sections
  keep their ridge in a curve, where čl. 2.3.1 makes the formation one-sided under both tracks, and the station
  sections keep their fall: both are left to the designer.
- **Broken cut slopes.** KTD Ž2 breaks cuts as it breaks fills; a section's cut rule takes one slope (or berms),
  so the cut slope stays one slope.
- **The structure gauge.** The structure gauge of ČSN 73 6320 (and its widening on a curve) is not among the
  sources, and the gauge zones of EN 15273-3:2025 Annex G are only partly dimensioned, so the pack's gauges are
  S11's recording envelopes and it has no `gauge.widening`.
- **Not used for values.** ČSN 73 6310, ČSN 73 6301 and ČSN 73 6360-1 (the pack's cant values come from the
  course texts that follow ČSN 73 6360-1).
