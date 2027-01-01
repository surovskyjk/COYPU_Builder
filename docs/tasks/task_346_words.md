# T-346: Words, units and signs of the COYPU manual

**Milestone:** the redesign to the COYPU manual, step 2 of 6. **Depends on:** nothing. **ADRs:** 0019.

## Context

The manual (`surovskyjk/COYPU_UI`, version 1.0.0, pages 27, 28 and 33) asks for words of the trade in place of words of programming. This step
changes texts that the user reads. Nothing moves, and no file format, command or calculation changes.

## Deliverables

- The texts and the number format in `client/addons/`, `client/locale/cs.po` and `client/locale/coypu.pot`, the tests that quote them
- The passages of `docs/manual/` that quote a changed text

## Contract

1. No sentence of the interface says "backend". A person reads "the calculation service", in Czech "výpočetní část", or "the program".
   Two kinds of text keep the word: the reasons of a failed start, which quote the program's log, and the command that installs an add-on.
2. The first field of the status bar says **Saved**, **Not saved** or **Ready** (no project, or one that was never saved) while everything runs. Any other
   state reads "Calculation service: starting" and so on. The tooltip gives the version as before.
3. A unit in a caption stands in square brackets: "Height [m]".
4. `Fmt.number` and `Fmt.count` write the minus sign U+2212 (`Fmt.MINUS`), except with `machine`. A field that reads a typed number takes both signs.
5. `JunctionMessages.family_title(junction)` names a built-in junction in words, "Turnout 1:9-300". A family with another name keeps it. The Inspector
   shows the family's own name in a tooltip.

## Acceptance criteria

- `check_catalogue.py`, `check_strings.py` and `extract_strings.py --check` pass.
- A shown negative number typed back into its field gives the same value.
- Every built-in family of `coypu_design/junctions/catalogue` with a radius or a ratio in its name gets a title.

## Out of scope

Spaces between thousands (they need the narrow space of the font in T-345), the German interface, the texts of the main screen's commands, which come
with the new main screen, and the messages of the backend, which T-344 is changing.

## Verification

The commands of CLAUDE.md, `uv run python ../tools/check_catalogue.py`, and the client's unit tests.
