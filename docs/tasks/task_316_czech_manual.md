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
