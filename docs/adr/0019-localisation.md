# ADR 0019 — Localisation: translatable client strings, keyed backend messages, one number formatter

Status: accepted (2026-12-10). It follows the Phase 2 definition's D47. Task T-168 carries it out.

## Context

D47 asks for a client ready for translation. English is the only language in the MVP, and Czech follows. The
manual is already written in English and Czech.

The client builds all of its UI in code. It has about 250 user-visible string assignments and about 200
constant sentences, and it does not call `tr()` anywhere.

The backend sends English sentences:
- error messages;
- source warnings;
- reader messages;
- feasibility issues.

The client shows them verbatim. In places it also recognises them by matching their English text, which
breaks the moment either side rewords a sentence.

Numbers are formatted by hand, in several places, with a fixed decimal point.

## Options compared

**Client message ids:**
- **English source text** (`tr("Open project")`). The gettext norm, readable in code, and Godot extracts
  it. Rewording an English string orphans its translations, but the `.pot` diff shows it.
- **Symbolic keys** (`tr("shell.open_project")`). Stable across rewording, but unreadable in code, and the
  English text needs a translation file of its own.

**Backend messages:**
- **Translate in the backend.** It would need the user's locale on the wire, and the MCP and plugin clients
  would get localised text they cannot match.
- **Keys plus arguments, translated in the client.** The backend stays locale-free and clients stay
  matchable. The English is kept beside each key as the fallback.

## Decision

1. **Client strings use English source text as their id.**
   - **Translation calls.** Every user-visible string goes through `tr()`, `tr_n()` for counts, and a context
     argument where the same English means different things.
   - **Formats.** A format is translated before it is filled: `tr("Loaded %d sources") % n`.
   - **Sentences.** A sentence is one unit. It is never assembled from translated fragments.
   - **What is not translated:** names from data and technical identifiers.
2. **Backend messages carry a key and arguments.**
   - **What a message holds.** Every user-facing sentence the backend sends has a stable dotted key
     (`import.no_crs`), named arguments with raw values, and its English text, rendered from a template kept
     beside the key.
   - **The backend never translates.**
   - **The client** shows the translation of the key when one exists, and the English otherwise.
   - **Matching.** The client recognises a message by its key or error code, never by its text.
   - **Where the tables live** (T-184 Part A). The table type (`MessageTable`), `render`, `keyed` and
     `MessageError` are in `coypu_kernel.messages`. A table is plain data, so every package holds its own, the
     pure ones included. A `MessageError` carries its `key`, its raw `message_args` and its English `message`;
     only `server` turns it into a wire error. `tools/gen_messages_doc.py` writes `docs/protocol/messages.md`
     from the tables, and CI runs its `--check`.
3. **One number formatter.** `Fmt` in `coypu_core` formats every number, length, chainage, speed, duration and
   count from the active locale. Units after a number are not translated.
4. **Tooling.**
   - **The `.pot`.** A deterministic extractor writes `client/locale/coypu.pot`.
   - **The CI check.** It fails on a user-visible literal outside `tr()`, and on a stale `.pot`.
   - **The pseudolocalisation test.** It walks the main panels and dialogs and finds no untranslated visible
     text.
5. **Languages.** English is the fallback. Czech is added as `.po` files when the user asks, with a language
   choice in Settings. Right-to-left is out of scope.
6. **New code follows the rule from its first line.** `docs/tasks/README.md` says so, and the CI check
   enforces it.

**Amended 2026-12-15 by ADR 0027 (§8).** For files the backend writes, a report's labels come from io-reports'
keyed table for the request's `language`. IPC replies stay untranslated.

**Amended 2026-12-15 (T-184 Part C).** A refusal of several errors carries `refs` on its `ErrorInfo`: one
`MessageRef` per error, in order, each with the error's key and raw values. An unkeyed error has an empty key and
its English. `message` stays the English of all the errors, joined with "; ". A client shows the refs through
`Messages.text`, joined with "; ", when there are refs. `refs` is empty on every other error, so the change is
additive on the wire.

**Amended 2026-12-22 (T-260).** Notes beside a result are keyed messages too: `corridor.build` and
`corridor.section` carry `notes`, each with a key, raw arguments and English, and for a build a station range.
The keys are `section.target_missing` and `section.no_surface_data`. A client shows them through
`Messages.ref_text`, like a refusal's refs.

**Amended 2026-12-23 (T-307).** The client ships a Czech catalogue, `client/locale/cs.po`.
- **The choice.** Settings offers the system's language, English and Czech. It is a user setting, taken once as the app
  starts, since the interface is built in code: a change waits for the next start.
- **Complete or red.** `tools/check_catalogue.py` compares the catalogue with the template, and a test runs it. After a
  change of a string, `--update` adds the new entries empty, and they are translated in the same change.
- **Contexts.** Where one English text needs two Czech ones, by gender or by meaning, the call has a context. A short
  label of the ribbon has the context `compact ribbon` or `ribbon tab`, so that its translation can be shorter.
- **The engine's controls.** `cs_engine.po` holds the texts of the file dialog, the text menu and the colour picker, which
  no script holds. A text of theirs that means something else in the client ("Cut") needs a context in the client.
- **Not translated.** The backend's keyed messages had no Czech templates until T-315 (below).

**Amended 2026-12-26 (T-315).** The backend's sentences read in Czech too, from `client/locale/cs_messages.po`.
- **One catalogue by key.** An entry's `msgid` is the message key, its comment the English template, its `msgstr` the
  Czech. `tools/message_catalogue.py` reads the backend's tables; `tools/check_catalogue.py` and a test compare them. When
  the English of a key changes, its Czech is marked `fuzzy` until a person has read it and deleted the mark.
- **Fields.** The Czech names the values of the English, with a format (`{x:.2f}`, `{s:km}` for a station), a plural form
  (`{n|zlom|zlomy|zlomů}`), the words of a value (`{side?left=vlevo|right=vpravo}`), a word of the backend (`{kind:word}`)
  or a sentence inside the sentence (`{reason:keyed}`, whose key is the argument `keyed`). `Messages.fill` shows them;
  numbers go through `Fmt`. Templates parted by ` || ` are tried in order: the first whose fields are all there is shown.
- **History.** `history.list` gives each step a key and its values, made from the command and its stored label. The file
  format does not change; a label no command writes any more is shown as it is stored.
- **Sentences raised as plain English.** The error frame looks a sentence without a key up in
  `coypu_server/plain_messages.py`, whose templates match the English of the code. It is a bridge for the older readers:
  a new sentence is raised by its key.
- **Names from the data** go to their control through `DataText`, which turns the engine's translation off for it: an
  alignment named "Track" stays "Track". A test finds a name that is shown without it.

**Amended 2027-01-01 (T-356).** German is added in parts, as `client/locale/de.po` and `de_engine.po`.
- **Not complete is allowed for German.** `de.po` holds only the entries that are translated, and a text that is missing shows
  in English. The check counts them and does not fail; a wrong entry (a placeholder, a line break, a plural form) fails as in Czech.
  `UserSettings.UNFINISHED_LANGUAGES` lists such a language, and Settings says it. When the last part is in, German becomes
  complete or red like Czech, and the list becomes empty.
- **Terms to confirm.** A line `# check: ...` above an entry marks a term that somebody who works with German railway terms has
  still to confirm. `--update` keeps it, and the mark is deleted once the term is confirmed.
- **New strings** need a Czech translation, as before. A German one is not required until German is complete.
- **Files and reports** that the backend writes have English and Czech labels only: the German interface asks for English ones.

**Amended 2027-01-01 (T-357).** `de.po` holds every text of the client. It stays allowed to miss one until the backend's messages
are in German too, so that a repair made meanwhile needs no German text to pass. The names of the library's built-in items come
from the backend in English and Czech, and the German interface shows the English ones.

**Amended 2027-01-01 (T-358).** `client/locale/de_messages.po` has every keyed message of the backend in German, by the same rules
as `cs_messages.po`. German is not required of a new text or message: what is missing shows in English and is counted by the check.
- A key whose English changed is marked `#, fuzzy` by `--update`. Czech fails until the mark is deleted. In German it counts as
  missing, because Godot skips such an entry.
- `UserSettings.PARTLY_ENGLISH_LANGUAGES` (T-356's `UNFINISHED_LANGUAGES`) keeps German, for the library's names, the reports,
  the drawings and the user manual; Settings says it.

## Consequences

- English output is unchanged.
- The client's code stays readable: strings are written in English in the code.
- Rewording an English UI string orphans its translations. The `.pot` diff in review shows which.
- Backend wording can change without breaking clients. Rewording a template does not change its key.
- MCP and plugin clients (ADR 0010) receive keys and arguments as well as English, so they can match messages
  reliably.
