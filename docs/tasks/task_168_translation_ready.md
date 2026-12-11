# T-168 — A translation-ready client, and messages with codes (D47)

**Milestone:** P2.M0. **Depends on:** T-164, and T-162, which edits the same shell files. Land it before it.
**ADRs:** 0019 (localisation), 0001, 0012 §3.

## Context

D47 asks for a client whose every user-visible string can be translated. English is the only language for
now, and Czech follows later. The architect's survey of the post-restructure tree found:
- **No translation at all:** no `tr()`, `tr_n()` or `atr()` call, and no `[internationalization]` in
  `project.godot`.
- **All UI built in code**, about 250 assignments in `coypu_shell`:
  - text, tooltips, titles, items, dialog texts and tab titles;
  - about 200 constant sentences, about 36 of them `%` formats;
  - about 160 `%` format uses;
  - 28 ribbon label, tip and full entries.

  The heaviest files are `import_dialog.gd`, `inspector_panel.gd`, `ui_shell.gd`, `settings_dialog.gd`,
  `envelope_export_dialog.gd`, `profile_panel.gd`, `layers_panel.gd` and `timeline_bar.gd`. `coypu_viewport`
  and `coypu_core` hold a few status sentences.
- **Hand-assembled sentences:** `"%s%s%s"` joins, an English noun passed into a refusal, `" · your change"`
  suffixes, and `count == 1 ? A : B` plurals.
- **Numbers formatted in GDScript with a fixed decimal point:** thousands grouped with a space, and the
  formatters for time, rate, speed, km and the Inspector's numbers.
- **English sentences from the backend,** shown verbatim:
  - error messages;
  - source warnings (`NOT_AVAILABLE_WARNING`, `REREAD_DIFFERS_WARNING`, `LEGACY_REASON`);
  - reader messages;
  - feasibility sentences, coming with T-173.

  The client also recognises some backend errors by matching English text: `contains("refusing to
  overwrite")` in the envelope export, and the no-CRS warning prefix in the import dialog.

The task has two parts in one worktree:
- **A, the client strings:** `tr()` everywhere, the formatters, the extraction tool and the CI check.
- **B, messages with codes:** the backend's user-facing sentences gain a stable key and arguments, and the
  client stops matching English text.

## Deliverables

**Part A:**
- Every `.gd` file under `client/addons/coypu_*` and `client/scene` that holds a user-visible string.
- `client/addons/coypu_core/core/fmt.gd` (new, `class_name Fmt`): every number, length, station, speed, time
  and count formatter. The existing formatters move there, and their callers use it.
- `client/project.godot`: `[internationalization]` with English as the fallback, and
  `client/locale/coypu.pot`, generated.
- `tools/extract_strings.py` (new): it writes the `.pot`.
- `tools/check_strings.py` (new): the CI check, with its allow-list `tools/strings_allow.txt`.
- `.github/workflows/ci.yml`: the check runs in CI.
- Tests:
  - `client/tests/unit/test_fmt.gd`;
  - `client/tests/integration/test_pseudolocale.gd`;
  - `backend/tests/test_check_strings.py` for the tools.
- `docs/tasks/README.md`: a rule that every new user-visible string goes through `tr()` and every number
  through `Fmt`.

**Part B:**
- `coypu_protocol`:
  - error frames and warning records gain `key: str` and `args: dict[str, str | int | float]`, beside the
    English `message`, which is kept;
  - the keys are listed in `docs/protocol/messages.md`, generated.
- `coypu_server`, `coypu_io_gis`, `coypu_design`: the user-facing sentences these packages emit are declared
  once, as keyed templates. The sentences that reach the client are:
  - error frames;
  - source warnings and reasons;
  - reader messages;
  - `Issue.sentence`.
- `client/addons/coypu_core`: `Messages.text(key, args, fallback)`. It translates by key when a translation
  exists, and otherwise shows the backend's English.
- The client's English-text matches are replaced by key comparisons.
- Tests: `backend/tests/test_message_keys.py`, and client unit tests.

## Contract

1. **`tr()` everywhere.**
   - **Plain text.** A user-visible string literal or constant reaches a control only through `tr()`, or
     `tr_n()` for a count.
   - **Formats.** A format string is translated before formatting: `tr("Loaded %d sources") % n`, never
     `tr("Loaded %d sources" % n)`.
   - **Sentences.** A sentence is one translatable unit. Never assemble it from translated fragments. Where
     a sentence is built from a noun today, write one sentence per case.
   - **Plurals** use `tr_n`.
   - **Context.** Identical English with different meanings gets a context: `tr("Open", "verb, file")`.
   - **What is not translated:** names from data (layer names, file names, entity names), units after a
     number, and technical identifiers (EPSG codes, `ifc_map` keys). Write them as plain strings, and list
     them in the allow-list by pattern.
2. **`Fmt`.** The locale of numbers is centralised:
   - `Fmt.number(value, decimals)`;
   - `Fmt.length_m(value)`;
   - `Fmt.station(s_m)`, the km+m chainage;
   - `Fmt.speed_kmh(value)`;
   - `Fmt.duration(seconds)`;
   - `Fmt.count(n)`.

   They take the decimal separator and grouping from the active locale (English: `.` and a thin space, as
   today's grouping). Today's output for English stays byte-identical, except where the review asks
   otherwise. Golden-like unit tests pin every formatter's English output against today's.
3. **The extraction tool** reads every `.gd` under `client/` (not `addons/gdUnit4`). It finds `tr("…")`,
   `tr("…", "context")` and `tr_n("…", "…", n)` with literal arguments, and writes a deterministic,
   sorted `.pot` with source references. A non-literal argument to `tr()` is an error, unless it is listed
   as a key passed through.
4. **The CI check** fails on a user-visible string literal that is not inside `tr()` or `tr_n()` and is not on
   the allow-list:
   - **What counts as user-visible:** an assignment to `text`, `tooltip_text`, `title`, `dialog_text` or
     `placeholder_text`; a call to `add_item`, `set_text`, `set_tab_title`, `add_tab`, `set_item_text` or
     `set_tooltip_text`; a ribbon entry's `label`, `tip` and `full`; a `const` that feeds any of them.
   - **What it prints:** `file:line` for each violation.
   - **The `.pot`:** CI regenerates it and fails if the committed one differs.
5. **Pseudolocalisation.** The integration test turns on Godot's pseudolocalisation:
   1. It opens the shell with a project.
   2. It visits Layers, the Inspector for a selected entity, the timeline, the profile, the settings dialog,
      the import dialog's first page and the ribbon.
   3. It asserts that every visible `Label`, `Button`, `CheckBox`, `OptionButton` item, `TabBar` tab and
      window title is pseudolocalised, or matches the allow-list.
6. **Part B, keys.**
   - **The key.** A message key is a stable dotted name such as `import.no_crs` or
     `design.transition_too_long`.
   - **The arguments** are named, not positional, and their values are the raw numbers. The client formats
     them through `Fmt`.
   - **The English template** lives beside the key in one table per package, and the backend's English
     `message` is rendered from it. Today's English messages stay byte-identical: test it for every key.
   - **The client** shows `Messages.text(key, args, message)`. It uses the translation of the key when one
     exists, and the backend's `message` otherwise.

## Invariants

- English output does not change, except formatting the review accepts. Every existing client test that
  asserts English text passes unchanged, or changes only by going through `Fmt` with the same result.
- No string is translated in the backend: it sends keys, arguments and English.
- `check_deps` passes. `Fmt` and `Messages` live in `coypu_core`, and every other addon may use them.

## Acceptance criteria

1. **The check passes** on the whole client, and fails on a planted literal in each user-visible position in
   contract 4. Test the tool on fixtures.
2. **Pseudolocalisation:** the walk of contract 5 finds no untranslated visible text.
3. **The `.pot`** is deterministic across two runs, and holds every ribbon entry and every dialog title.
4. **`Fmt`** gives today's English output for every value the existing tests use. A test locale with `,` as
   the decimal separator formats with `,` everywhere `Fmt` is used. Grep shows no `%.Nf` or `String.num` in
   UI code outside `Fmt`.
5. **Part B:**
   - every user-facing backend sentence has a key: a test walks the template tables and the code that emits
     messages;
   - every English message is byte-identical to before;
   - the client has no `contains(`, `begins_with(` or `==` against backend English (grep).
6. **Mutants**, each failing a test:
   - a `tr()` removed from a dialog title;
   - a `tr()` applied after `%`;
   - a key whose English template differs from the old message;
   - the client matching English instead of a key.

## Out of scope

- A Czech translation, and a language switch in Settings (later; the user's call).
- Right-to-left layout.
- Translating the manual (it already has `en` and `cs`).

## Verification

- The whole client suite through `tools/run_client_tests.py`.
- The backend suite (Part B and the tools).
- `check_deps`, ruff, ruff format, `gen_protocol_docs --check`.
- The new string check, and the `.pot` check.

## Report back (per part)

- Deviations first.
- Each criterion with its evidence.
- The counts: strings wrapped, formatters moved, keys declared.
- The mutant table.
- The files changed, with the diff stat.
