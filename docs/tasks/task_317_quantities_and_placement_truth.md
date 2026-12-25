# T-317: Quantities and placement that tell the truth

**Milestone:** Phase 4, engineering. **Depends on:** T-297, T-303, T-304. **Closes:** F470, F472, F477, F478, F480, F482, F456, F459.
The audits of T-302 to T-304 left eight places where a number or a position is wrong or silent. An engineer who finds one of them stops trusting the rest.

## Contract, in this order (cut from the end)

1. **F470. A missing corridor is said.** A design with a section but no built corridor is named in the quantities (its own row state, in the reply, the panel, XLSX and PDF) and by the checks, instead of being left out or blamed on the terrain.
2. **F477. No ballast twice.** The built-in double section's two beds meet in one shared middle point, as the Czech double does. A test over every built-in and pack section: no two areas of one section overlap by more than 1 cm² at any cant from -150 to 150 mm.
3. **F478. The formation widens in a canted curve.** The path beside the track keeps the width it has on straight track, on the outer side too: the formation's edge, the ditch and the cable trough move out with the ballast's toe. Decided so because the path is a working space, not a leftover. The slopes and the formation's crossfall stay. The quantities follow. Chapter 22 and the pack's README say it.
4. **F480. Signals and boards along a platform** stand behind its rear edge when the platform is narrower than 6 m, else at the nearer end of the platform; the rule says which. Never inside the platform, never on its warning strip.
5. **F472. One answer about missing terrain.** Structures, placed objects, corridors and quantities use one function for "is the ground here known", and report the same state when one of several terrain sources is unavailable.
6. **F482. Rules look again.** A rule whose surroundings changed since it ran (a track beside it, a platform, a structure) is marked out of date with the reason, and one command runs all such rules again, in one undo step. A portal's mast offset is measured from the outermost track it spans.
7. **F456. The Czech pack's wires meet their cantilevers**, proven by T-300's test over the pack's rules; mend what does not.
8. **F459. The checks of cables join the check run** and its report, with their limits and sources.

## Limits

- Golden files change only through `tools/make_golden.py`; each change is listed with its reason and size.
- Values and sources of the Czech pack stay as they are; a missing value is reported, not made up.
- Speed: a corridor of 10 km and a check run of the sample project take at most 5 % longer.

## Acceptance criteria

1. One test per finding that fails at the base.
2. A table in the report: quantities of the sample tram line and of the Czech double-track example before and after, with the cause of each difference.
3. Chapters 17, 20, 22 and 24 (en, cs) where they describe the changed behaviour.

## As built
