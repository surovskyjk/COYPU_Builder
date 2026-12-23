# cz_trolleybus: Czech trolleybus limits for COYPU Builder

A catalogue pack (ADR 0022 §3) that holds one rule pack, `rules/cz_trolleybus.yaml` (`coypu/rules/1`), for the
design checks and the overhead line's layout rule of trolleybuses. The rule-pack chooser of the Checks group
offers it for a trolleybus design.

The cited documents are not included. The pack holds only values and short references to them. A designer checks
each value against the edition in force before relying on it.

| Limit | Value | Source | An issue is |
|---|---|---|---|
| Gradient of the road | 12 % | Vyhl. 177/1995 Sb., § 66(3) | an error |
| Stagger, offset and spans of the overhead line | 0.1 m, 0.3 m, 10 to 40 m | typical; the longest span from a secondary source | not checked: the layout rule reads them |

## Open points

- The reach of the collectors, the poles' distance from the kerb and the height of the wires have no number in the
  sources, so no check holds them.
