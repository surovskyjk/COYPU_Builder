# T-315: Czech to the end: messages, history and names

**Milestone:** Phase 4, interface. **Depends on:** T-307, T-184. **ADR:** 0019.
T-307 brought the interface in Czech. Still English in it: every sentence the backend sends (errors, warnings, check details, import reports, reasons why something is stale), the step names in History and Undo, units and words a report builds, and the texts of the bundled items that have a Czech title but an English description. A half-translated window looks unfinished.

## Contract, in this order (cut from the end)

1. **The backend's keyed sentences in Czech in the client.** One catalogue for all keys (`docs/data-contracts`' message table is generated from them), in the client beside `cs.po`, filled through `Messages` with the named fields formatted by `Fmt`, plural forms included. The same completeness and placeholder test as T-307's. A sentence without a key gets one.
2. **History and Undo:** step names by key and fields, not by an English text. Entries of older projects keep their stored text.
3. **Names from the user's data are never translated.** Labels that show such names turn the engine's own translation off (an alignment called "Track" stays "Track"). One helper, used everywhere such names are shown, and a test that looks for labels bound to names without it.
4. **What the backend writes in the project's language or the chosen one:** sheets, reports, estimates and the check report have a language choice already. Look at each export in Czech for English leftovers and mend them.
5. **The screen itself.** Go through the app in Czech with the capture scenarios (`"locale": "cs"` is allowed since this batch): cut texts, wrong plural forms, English leftovers, two Czech words for one thing. The terms of T-307's table hold; change one only where it is wrong, and list it.

## Acceptance criteria

1. The completeness test covers every key the backend can send. A pseudo-locale run shows no unkeyed sentence in the flows of `test_pseudolocale`.
2. Captures in Czech at 1280 × 800: start, Home, Construct, Review, checks, quantities, sheets, library, import dialog, cables, trains, Settings. Judged one by one.
3. Client unit tests in both languages for what changed.

## As built
