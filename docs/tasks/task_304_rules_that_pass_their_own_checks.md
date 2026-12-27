# T-304 — The Czech rules place what the Czech checks accept

**Milestone:** Phase 4, correctness. **Depends on:** T-266, T-277, T-292, T-293. **ADRs:** 0022, 0030.

## Why

A small station built only with the Czech pack's rules gets 5 errors and 10 warnings from the same pack's checks: a main signal at 2.724 m from the axis and the station name board at 2.452 m where the station's free space is 3.0 m, and a
shelter that stands on a platform at 2.890 m.

## Contract

1. **On a platform is not beside the track.** `checks/free_space.py` leaves platforms out; it also leaves out what stands on one (its footprint inside the platform's plan, its foot at the platform's surface), and checks that instead
   against the platform's own limits (the safe strip along the edge) if the pack gives them.
2. **Offsets that fit.** Each Czech rule and layout places its objects by the free space of the place it is used in: signals, boards, furniture, masts, line signs, lineside cabinets. Where the pack has the limit, the rule reads it, and the
   offset is that limit plus half the object's width, never less than the rule's own; no number is written twice.
3. **A test that builds the station.** `backend/tests/`: a two-track station with platforms, signals, name boards, shelters, lights, masts, a turnout, a crossing and line signs, placed only by rules of `cz_rail`; all checks of `cz_rail` run;
   no error and no warning about a placed object. The same for `cz_tram` (stops, masts, signs) and, with the generic pack, for the built-in rules.
4. Anything left that is a real conflict of the rules: name it in the report with the numbers.

## Acceptance criteria

1. The tests of item 3, with the count of issues before and after in the report.
2. One capture at 1280 × 800 of the station from above and from the platform, judged.
3. New values in a pack carry their source or are marked `typical`. No source is named outside the packs and manual chapter 35.

## As built

**The rules.** `coypu_design/systems/free_space.py` runs after every rule. The server gives it, as `RuleInputs.beside`, the pack's free space, gauge outline
and safe strip, the station ranges and the tracks of the mode, and each item's shape above the top of rail (`RoleShape.beside`, cut from its mesh).

- Signals, boards, posts and whistle boards move out to the limit of their place plus the half of the object that faces the track, measured in the track
  frame. The rule's own offset stays the least. A main signal stands at 2.9 m on the open line and 3.3 m in a station range, the dwarf at 2.35 m.
- A signal or board inside the limits of the next track goes to the outer side of its own (`rule.other_side`, in `moved`), 0.5 m steps back from a board
  that stands there already.
- A mast beside a platform on its side stands behind it, with every pack; its definition's `reach` grows with the offset.
- Name boards and furniture keep off the safe strip, and a name board's foot is wholly on the platform.
- `design.set_track_use` runs these rules again, and a change of a platform also the catenary. A run that would place what stands there already writes
  nothing, so the masts of a copied variant keep their objects.

**The checks.** An object whose foot is on a platform (`platforms.on_platform`) is left out of the free space and held to the new limit
`platform.safe_strip.min` by `platform.safe_strip` (`checks/platform_strip.py`; 0.8 m in `cz_rail`, marked `typical`). The gauge check leaves out a platform
no higher than the pack's `platform.height_above_rail_m` when the pack gives `platform.edge_offset.min`, which holds it instead. A level crossing over
several tracks gives a record for each, so no track counts as unprotected.

**The station of the tests** (`tests/station_of_rules.py`): two tracks 5 m apart, two platforms, a turnout, a crossing, a curve and a change of gradient.
Issues about placed objects, before and after:

| Station | Before | After |
|---|---|---|
| `cz_rail` | 14 errors, 15 warnings | 0 |
| `cz_tram` | 2 errors | 0 |
| the built-in rules and example pack | 5 errors | 0 |

`cz_tram` has no rule for stops or masts, so its test runs the built-in ones with their mode set to tram. The built-in station's 5 errors include a signal
whose place lay along a platform; the test's turnout stands so that it does not.

**Real conflicts left.** A signal or board whose station lies along a platform on its side stands inside the platform (a clash of 0.2 m for the built-in
signal). The dwarf signal's source allows 1.7 m from the axis below 0.759 m, and the pack's gauge outline is 2.2 m wide from 0.3 m up: the rule follows the
outline. A portal keeps its `mast_offset`.
