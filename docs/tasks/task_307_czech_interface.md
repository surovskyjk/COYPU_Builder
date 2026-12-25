# T-307 — A Czech interface

**Milestone:** Phase 4, interface. **Depends on:** T-168, T-289, T-306. **ADRs:** 0012, 0019. **Finding:** F450.

## Context

The client was made ready for translation in T-168, but `client/locale` held the template alone, and Settings had no
choice of a language. Its users are Czech engineers.

## Preconditions

`tools/extract_strings.py` writes the template from every `tr()` and `tr_n()`. Backend messages have keys, and the
client shows their English while a key has no translation.

## Deliverables

- `client/locale/cs.po` and `cs_engine.po`, registered in `client/project.godot`.
- `client/addons/coypu_shell/settings/user_settings.gd`, `ui/dialogs/settings_dialog.gd`, `ui/shell/ui_shell.gd`,
  `client/scene/main.gd`: the choice, its place in the user's file and the start that takes it.
- `tools/check_catalogue.py`, `backend/tests/test_czech_catalogue.py`, `client/tests/unit/test_language.gd` and
  `test_czech_fits.gd`; `tools/run_client_tests.py` for the language of the suites.
- Contexts in the scripts where one English text needs two Czech ones.
- The Settings chapter of the manual in both languages, and ADR 0019.

## Contract

1. **The catalogue** translates every entry of `coypu.pot`, contexts and three plural forms included. Placeholders, units and
   key names stay as in the source, and `%s` keeps its order.
2. **The choice** in Settings: as the system, English, Čeština. `[interface] language` in the user's settings is `system`, `en`
   or `cs`; any other value counts as `system`. A change needs a restart, and the dialog says so.
3. **`UserSettings.apply_language()`** is called once in a process, before a text is built. With `system` it sets nothing, so
   the engine's own choice and `--language` stay.
4. **`problems_of(template, catalogue)`** in `tools/check_catalogue.py` gives one sentence per fault; `--update` adds new
   entries empty and drops the ones left over.

## Invariants

- The English texts do not change.
- Terms come from the Czech manual, one Czech term for one English one.
- The tests that compare English texts do not depend on the machine's language: `run_client_tests.py` sets it, in one place.
- A label that does not fit gets a shorter text before the layout changes.

## Acceptance criteria

1. The check fails on a missing entry, an empty one, one left over, a missing plural form and other placeholders.
2. The choice survives a restart; an unknown value is ignored; the dialog says when a restart is needed.
3. In Czech, at 1280 × 800, every ribbon tab and every dialog of the shell fits in both styles.
4. The client's suites pass in English on a machine of any language.

## Out of scope

The backend's keyed messages, the texts of the command-line tools, and the names of commands in the Czech manual.

## Verification

    uv run --no-sync python ../tools/check_catalogue.py
    uv run --no-sync pytest tests/test_czech_catalogue.py tests/test_run_client_tests.py
    uv run --no-sync python ../tools/run_client_tests.py -a tests/unit

## Report back

The terms that need the owner's decision, the labels that were shortened, and what stays English.

## As built

- **Start.** `main.gd` calls `apply_language()` in `_enter_tree`, before the shell builds its controls. A project switch reloads the
  scene and does not take the language again. A capture run is in English unless its scenario names a locale.
- **Contexts.** `None` (transition, track category, list), `New` (camera path, variant), `Plan` (band, viewport), `Sections`,
  `Place`, `Set`, `Table`, `Ramp`, `From`, `Horizontal`, `Modified`, `Cut` and `Export report…` have one where a second meaning needed it.
  `Cut` is also an entry of the engine's text menu, where it means something else.
- **Short labels.** The ribbon tab is *Výhybky*; the compact ribbon has *Ověřit*, *Přidat*, *Import*, *Export* and *Objekt* for the check
  run, a new topic, the BCF import and export, and a structure. *Z CSV…*, *Do CSV…* and *Půdorys* are short in both styles.
- **Sentences put together from words** did not translate: the notice of too many terrain tiles is now one sentence with a plural, and the
  field names in the import dialog's reasons go through `tr()`.
- **A decimal comma** was refused or cut off in three places: the height of an object (refused), a number among a design object's user
  properties ("2,5" was stored as 2) and the buffer's upper bound. All read it now, through `NumberField.plain`.
- **What stays English:** the backend's keyed messages, the names of the steps in the history, and names from data.
- **Tests changed.** `test_item_titles`, `test_equip_tab` and `test_count_plurals` brought Czech texts of their own, or expected English
  around a Czech title; they now read the catalogue.
