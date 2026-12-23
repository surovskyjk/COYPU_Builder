# cz_street: Czech street and tram signs

Czech road signs that go with a tram line, a stop and a level crossing, tram signs, signals and stop posts, and
the rule that places a tram line's speed boards and stop names.

A catalogue pack (ADR 0022 §3), bundled with the app. **Import pack…** in the Library lists it; importing it
copies every definition into the project.

Every face is drawn anew from its described geometry. The pack holds no document, no figure and no operator's
name, logo or livery. The cited decree is not included: the pack holds a short reference to it and the values.

Each file keeps its values' sources in its `sources:` map (ADR 0030), by parameter. An entry marked
`typical: true` is a value that no cited source gives, or one read only from a public page; its note says what
was used. The app shows a parameter's source in the Inspector of a placed item.

## What is in it

| File | Sign | Name |
|---|---|---|
| `items/cz_sign_p4_give_way.yaml` | P 4 | Dej přednost v jízdě |
| `items/cz_sign_p6_stop.yaml` | P 6 | Stůj, dej přednost v jízdě |
| `items/cz_sign_p2_priority_road.yaml` | P 2 | Hlavní pozemní komunikace |
| `items/cz_sign_b20a_speed_limit.yaml` | B 20a | Nejvyšší dovolená rychlost |
| `items/cz_sign_b21a_no_overtaking.yaml` | B 21a | Zákaz předjíždění |
| `items/cz_sign_a25_tram.yaml` | A 25 | Tramvaj |
| `items/cz_sign_a29_crossing_with_barriers.yaml` | A 29 | Železniční přejezd se závorami |
| `items/cz_sign_a30_crossing_without_barriers.yaml` | A 30 | Železniční přejezd bez závor |
| `items/cz_sign_a31a_distance_240.yaml` | A 31a | Návěstní deska (240 m) |
| `items/cz_sign_a31b_distance_160.yaml` | A 31b | Návěstní deska (160 m) |
| `items/cz_sign_a31c_distance_80.yaml` | A 31c | Návěstní deska (80 m) |
| `items/cz_sign_a32a_warning_cross.yaml` | A 32a | Výstražný kříž pro železniční přejezd jednokolejný |
| `items/cz_sign_a32b_warning_cross_tracks.yaml` | A 32b | Výstražný kříž pro železniční přejezd vícekolejný |
| `items/cz_sign_ip6_pedestrian_crossing.yaml` | IP 6 | Přechod pro chodce |
| `items/cz_sign_ip4b_one_way.yaml` | IP 4b | Jednosměrný provoz |
| `items/cz_sign_ip11a_parking.yaml` | IP 11a | Parkoviště |
| `items/cz_direction_board.yaml` | — | Směrová tabule |
| `items/cz_tram_stop_post.yaml` | IJ 4d | Označník tramvajové zastávky |
| `items/cz_tram_speed.yaml` | — | Omezení rychlosti |
| `items/cz_tram_speed_end.yaml` | — | Konec omezení rychlosti |
| `items/cz_tram_speed_warning.yaml` | — | Předvěstní štít |
| `items/cz_tram_zone.yaml` | — | Zóna |
| `items/cz_tram_signal_stop.yaml` | S 15a | Světelný signál pro tramvaje: Stůj |
| `items/cz_tram_signal_straight.yaml` | S 15b | Světelný signál pro tramvaje: Volno přímo |
| `items/cz_tram_signal_left.yaml` | S 15c | Světelný signál pro tramvaje: Volno vlevo |
| `items/cz_tram_signal_right.yaml` | S 15d | Světelný signál pro tramvaje: Volno vpravo |
| `items/cz_tram_switch_signal.yaml` | — | Návěstidlo výhybky |
| `items/cz_tram_section_insulator.yaml` | — | Úsekový dělič |
| `items/cz_tram_pantograph_down.yaml` | — | Stáhni sběrač |
| `items/cz_tram_pantograph_up.yaml` | — | Zvedni sběrač |
| `items/cz_tram_stop_name_board.yaml` | — | Tabule s názvem zastávky |
| `layouts/cz_tram_signs.yaml` | — | Speed boards, warning shields and stop names by rule |
| `cz_street_library.recipe.yaml` | — | Builds a project holding every item and the layout rule |

A sign's face looks towards the traffic that runs with the stations. Turn it by 180 degrees for the other
direction. The distance boards and the direction board have a parameter `side`: 1 for the right-hand side of the
road, -1 for the left.

## How to import it

1. In the Library, choose **Import pack…**, then **Bundled ▾** beside **Choose…**, and pick **Czech street and
   tram signs (cz_street)**. The dialog lists what the pack holds and any conflict with the project's
   definitions.
2. Place the road signs, the signals and the stop posts by hand (Place). Write the stop's name and its lines in
   the Inspector.
3. Place the speed boards and the stop names by rule: Construct, Systems, **Signs**, rule `cz_tram_signs`. It
   reads the active tram rule pack's `cant_deficiency.max`, so a tram pack must be active.

The recipe `cz_street_library.recipe.yaml` builds the same library into a new project from the backend folder:
`uv run coypu-builder-backend build <pack>/cz_street_library.recipe.yaml -o <folder>/cz_street_library.coypub`.

## Where the values come from

| Values | Source |
|---|---|
| The look and the meaning of the road signs, the crossing's boards and the tram light signals | Vyhl. 294/2015 Sb. |
| Height and size classes of the road signs | typical, in the range of the technical conditions for road signs |
| Tram speed boards, warning shield, zone, section boards, switch signal | typical, as described publicly |

## Typical values

| Value | Used | Why |
|---|---|---|
| Size of a road sign | triangle 900 mm, disc 700 mm, square 500 mm | the basic size class, read from public product pages |
| Lower edge above the ground | 2.0 m; 1.2 m for the distance boards | between the values beside a road and over a footpath |
| Tram speed board | 200 × 300 mm | no cited source gives it |
| Tram light signal | 450 × 360 mm, lamps 108 mm | no cited source gives them |
| Stop post | top edge 3.4 m | inside the 3.2 to 3.6 m of a published city design manual |
| Section boards | 300 × 300 mm at 4.5 m | the least size described publicly; near the contact wire |
| Warning distance | 60 m | about one braking distance from 50 km/h |

## Open points

- **The decree's exact drawings** are not reproduced: the figures on the triangles, the car, the person and the
  tram are simplified. Check a face against the decree before printing it.
- **The tram signs** differ between networks. The pack has the common form; check the operator's own rules.
- **Direction boards** take one destination. A board with several takes several items.
