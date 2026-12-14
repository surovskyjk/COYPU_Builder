# T-184 — Messages with keys: keyed templates for every user-facing backend sentence

**Milestone:** P2.M0 (runway). **Depends on:** T-168 Part A (the seam: `ErrorInfo.key/args`, `MessageRef`,
`warning_refs`, `Messages.text`), T-166 B2 and T-173 (the last packages to add sentences before this sweep).
**ADRs:** 0019 (message keys), 0001.

## Context

T-168 made every client string translatable and added the seam for backend messages: an error frame carries
`key` and `args` beside its English `message`, and a warning list carries `warning_refs` parallel to
`warnings`. Only a few backend sentences use the seam so far. About 270 sites still build English inline, and
the client still recognises some backend messages by matching their English text. This task declares every
user-facing backend sentence once, as a keyed template, and removes every English match from the client.

## Deliverables

- `coypu_protocol`: the template table type, and `docs/protocol/messages.md` generated from the tables (a
  `--check` mode in the generator, run in CI beside `gen_protocol_docs.py --check`).
- One template table per package that emits user-facing sentences: `coypu_server`, `coypu_io_gis`,
  `coypu_io_landxml`, `coypu_io_coypu`, `coypu_design`, `coypu_document` (refusal and damage sentences), and
  any other package the walk in acceptance 1 finds.
- Every emitting site renders its English through its key: error frames, source warnings and reasons, reader
  messages, `Issue.sentence`, refusal sentences of commands, and job and save sentences.
- `client/addons/coypu_core`: `Messages.text(key, args, fallback)` used wherever a backend sentence is shown.
- The client's English-text matches replaced by key comparisons. Known sites: the envelope export,
  `_with_server_hint`, `NO_CRS_WARNING_PREFIX`, the `ui_shell` and `session` fallbacks. Find the rest by grep.
- The capture driver: a scenario key `locale` (for example `"locale": "pseudo"`), so a capture can be taken
  with pseudolocalisation on.
- Tests: `backend/tests/test_message_keys.py` (extend), client unit tests.

## Contract

1. **The key** is a stable dotted name: `<area>.<what>`, for example `import.no_crs`,
   `design.transition_too_long`. Keys are never reused for a different meaning.
2. **The arguments** are named, never positional. Their values are raw numbers, ids or names, never
   pre-formatted numbers. The client formats numbers through `Fmt`.
3. **The English template** sits beside the key in its package's table. The backend's English `message` is
   rendered from it and is byte-identical to today's sentence for every key.
4. **The client** shows `Messages.text(key, args, message)`: the translation of the key when one exists, the
   backend's `message` otherwise.
5. **Warnings** carry a `MessageRef` in `warning_refs` for every entry of `warnings`, in the same order.

## Invariants

- No user-visible backend sentence is built outside a template.
- The client never compares backend English: it compares keys.
- `domain`-level packages stay pure: a template table is data, with no I/O and no protocol types (ADR 0012).

## Acceptance criteria

1. **Coverage.** A test walks the template tables and the code that emits messages (an AST walk for
   f-strings, `%` and `.format` reaching a `message`, `sentence`, `reason` or warning) and finds no sentence
   outside a template. Report its allow-list, each entry with its reason.
2. **Byte identity.** For every key, the rendered English equals the sentence the code produced before this
   task, given the same arguments. Build the reference from the code at the base commit, not by hand.
3. **The client.** A grep finds no `contains(`, `begins_with(`, `==` or `match` against backend English in
   `client/`. Report each remaining hit and why it is allowed.
4. **Generated docs.** `messages.md` lists every key with its arguments and English template; CI fails when
   it is stale.
5. **Pseudolocale capture.** A capture with `"locale": "pseudo"` of an import with a warning and a refused
   design edit shows both sentences pseudolocalised through their keys (a test translation catalogue holds
   the two keys).
6. **Mutants**, each failing a test:
   - a key whose English template differs from the old message;
   - an emitting site that builds its English inline again;
   - the client matching English instead of a key;
   - a warning list whose `warning_refs` is one short.

## Out of scope

- Translating the catalogues into Czech or any other language.
- Rewording any sentence: the English stays byte-identical.

## Verification

- The full backend suite, then the full client suite through `tools/run_client_tests.py`.
- `check_strings.py`, `extract_strings.py --check`, `gen_protocol_docs.py --check`, the messages generator's
  `--check`, `check_deps.py`.

## Report back

Deviations first; each acceptance criterion with its evidence and test names; the count of keys per package;
the allow-lists; the mutant table; the counts.

## Part A outcome and Part B (2026-12-14)

**Part A** landed the infrastructure and one slice end to end:

- the table type, `render`, `keyed` and `MessageError` in `coypu_kernel.messages`, not `coypu_protocol`,
  because pure packages may not import protocol (ADR 0012). The error's values are `message_args`, since
  `args` would overwrite `BaseException.args`;
- the tables of `coypu_server` and `coypu_io_gis`, the generator `tools/gen_messages_doc.py` with its CI check;
- the envelope export, keyed from the raise sites to the client's dialog, which compares keys.

The wire's English is unchanged: the same 540 distinct sentences before and after, normalised. The keyed
messages rose from 25 to 43.

**Part B** is the rest of this specification:

- the sweep of the modules that `PENDING_MODULES` in `tests/test_message_keys.py` lists;
- `warning_refs` in the import inspection's result, and the no-CRS warning matched by key;
- the client's last English matches (`_with_server_hint`, the licence line, `NO_CRS_WARNING_PREFIX`);
- the design's station sentences;
- the capture driver's `locale` key and the pseudolocale capture.
