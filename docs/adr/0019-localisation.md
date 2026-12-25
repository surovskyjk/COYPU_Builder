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
- **Not translated.** The backend's keyed messages have no Czech templates yet: the client shows their English.

## Consequences

- English output is unchanged.
- The client's code stays readable: strings are written in English in the code.
- Rewording an English UI string orphans its translations. The `.pot` diff in review shows which.
- Backend wording can change without breaking clients. Rewording a template does not change its key.
- MCP and plugin clients (ADR 0010) receive keys and arguments as well as English, so they can match messages
  reliably.
