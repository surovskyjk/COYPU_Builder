# T-358 German, part 3: the messages of the calculations

Parts 1 and 2 (T-356, T-357) brought every text of the client into German. This part translates the backend's 1,929 keyed messages
and the 137 words their values may be: errors, warnings of imports and checks, and the names of the steps in History.

## Contract

- `client/locale/de_messages.po`, by key, in the form of `cs_messages.po` (ADR 0019). `tools/message_catalogue.py` checks and
  writes both; `tools/check_catalogue.py` runs it and counts the German messages.
- German may miss a message, which then shows in English. A wrong field, number format or quotation mark fails, as in Czech. A
  message whose English changed is marked `#, fuzzy` and counts as missing.
- Settings no longer says that German is unfinished. It says what stays English: the library's names, the reports,
  the drawings and the user manual.

## Acceptance

- `check_catalogue.py`: 0 problems, 1,929 of 1,929 messages in German.
- `test_czech_messages.py`, `test_german_catalogue.py`, `test_language.gd` and `test_messages.gd` pass.
- Pictures of the messages in German at 1280 × 720.

## Decisions

- German is not made complete or red, as part 1 had planned. Every later change would need a German text before it could pass, and
  nobody has confirmed the railway terms yet. Changing this is one word in `message_catalogue.py` and one in `check_catalogue.py`.
- `UserSettings.UNFINISHED_LANGUAGES` is now `PARTLY_ENGLISH_LANGUAGES`, because the list keeps its entry for another reason.
- A station is written as the other messages of its kind write it in Czech, with the same unit.
- Entries of `de_messages.po` can carry `# check: ...` too, and `--update` keeps it.
- No translation service and no new dependency were used.
