# cz_tram: Czech tram limits for COYPU Builder

A catalogue pack (ADR 0022 §3) that holds one rule pack, `rules/cz_tram.yaml` (`coypu/rules/1`), for the design
checks and the layout rules of trams. The rule-pack chooser of the Checks group offers it for a tram design.

The cited documents are not included. The pack holds only values and short references to them. A designer checks
each value against the edition in force before relying on it.

| Limit | Value | Source | An issue is |
|---|---|---|---|
| Track spacing, straight and R ≥ 1 000 m | 3.0 m | Vyhl. 177/1995 Sb., § 53(2) | an error |
| Gradient until 31 December 2026 | 80 ‰ | Vyhl. 177/1995 Sb., § 54(2) | an error |
| Gradient from 1 January 2027 | 90 ‰ | Vyhl. 177/1995 Sb., § 54(2) as changed by Vyhl. 237/2026 Sb. | an error |
| Radius | 25 m (50 m for a new passenger line) | ČSN 73 6412, from a secondary source | a warning |
| Cant | 150 mm | secondary sources, which give 100 and 150 mm | a warning |
| Platform edge from the axis | 1.35 m | ČSN 73 6425 and ČSN 28 0318, from a secondary source | a warning |
| Platform height | 0.16 to 0.24 m, built at 0.20 m | ČSN 73 6425, from a secondary source | a warning |
| Stagger, offset and spans of the overhead line | 0.2 m, 0.4 m, 10 to 40 m | typical | not checked: the layout rule reads them |

The gradient follows the project's date for rules (`rules.date`), else today's.

## Open points

- The structure gauge of ČSN 28 0318 is not among the sources, so the pack has no gauge and the gauge check
  reports "not checked".
- The cant ramps, the vertical curves and the widening of the track spacing in a curve are in standards that are
  not among the sources.
