# T-316: The Czech manual speaks the Czech interface's words

**Milestone:** Phase 4, documentation. **Depends on:** T-307. **ADR:** 0019. **Closes:** F487.
The Czech manual was written when the interface was English. It names the commands in English, often with a Czech word in brackets. A reader with the Czech interface looks for *Nový projekt…* and finds "New project…" in the manual.

## Contract

1. Every command, tab, panel, field, option, message and tooltip that the Czech manual names is named with the exact text of `client/locale/cs.po`, at every place, in bold where it was. The English name stays in brackets once per chapter only for the tabs and panels, so that a reader of the English interface still finds their way.
2. What the interface does not have in Czech (file keys, command line, the backend's names of kinds in files, keys on the keyboard) stays as it is and is set as code.
3. The Czech itself: read each chapter as an engineer would. Mend word-for-word translations, wrong terms (`docs/tasks/README.md` and the term table of T-307), endless sentences and wrong cases. Facts, numbers and the order of the chapter do not change; anchors and links keep working.
4. A small test (`backend/tests/test_czech_manual.py`): the bold texts of the Czech manual that are an English text of the template, and not a Czech one too, are listed as faults, with a short list of allowed exceptions. It keeps the manual in step when a text changes.

## Acceptance criteria

1. The test passes; the hygiene, prose and link tests of the manual pass.
2. The report names the texts of the interface whose Czech is wrong or differs between two places, seen while reading: a table of msgid, present Czech, proposed Czech. `cs.po` itself is not edited here.

## As built

All 37 chapters and the index name every command, tab, panel, field, option and message with the text of `client/locale/cs.po`. Command and file names, keys on the keyboard and the names of rules and families are set as code.

- The English name stands in brackets once per chapter, only at tabs and panels. The alternative texts of the pictures use the Czech names too. The pictures themselves still show the English interface.
- A message that the Czech interface still shows in English is quoted in English, in italics, with its Czech meaning beside it: the legend of the diagnostics, the states of the backend and what the backend itself reports. T-315 translates most of them; the quotes then change in chapters 02, 04, 06 and 10.
- Terms, one per thing: *trasa* (an alignment), *stavební objekt* (bridge, tunnel, culvert, wall), *kolejové spojení* (turnouts and crossings together), *niveleta* and *lom nivelety*, *kolejové lože*, *vada* (a finding of the checks), *nález* (of a sheet or of the IFC check), *odsazení*, *průjezdný průřez*, *okolí*, *uložený pohled*, *druh dopravy*, *balíček pravidel*, *styl* Technický or Sandbox, *nápověda* (a tooltip).
- Sentences translated word for word were written anew. The facts, the numbers and the order of the paragraphs did not change, except one fact that was wrong: chapter 12 called the group *Trasa* a tab.
- Headings that held an English name were renamed, so their anchors changed (chapters 04, 05, 06, 08, 10 to 14, 19 to 22, 24 to 30, 33, 35). Every link in the two manuals follows; one dead link in chapter 03 is mended.

`backend/tests/test_czech_manual.py` compares every bold text, also each step of a menu path, with the template and with `cs.po`: a bold text that is an English text of the interface and no Czech one is a fault. One exception is allowed, the state *connecting*, because the status bar shows it untranslated. An exception that no chapter uses fails too. No test looked at the links of the manual before, so the same file checks that every link of the Czech manual leads to a page and to a heading of it.

`cs.po` was not edited. The report lists its doubtful texts.
