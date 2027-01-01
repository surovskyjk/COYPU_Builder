# Implementation task specifications

Each `task_*.md` in this directory is a **self-contained work order** for one worker session. A worker is
expected to open the repository cold, read only its own task file plus the documents that file names, and
finish without further architectural input.

Tasks are authored by the architect session and tracked in [`ROADMAP.md`](../../ROADMAP.md). Workers do not
edit the roadmap, do not edit other task files, and do not invent scope.

## Structure of a task file

| Section | Meaning |
|---|---|
| **Context** | Why this exists and which roadmap milestone it serves |
| **Preconditions** | What already exists in the repository, and which tasks must have landed first |
| **Deliverables** | The file paths this task creates or modifies (rule 2 covers when another file must change) |
| **Contract** | Interfaces, data shapes and semantics that downstream tasks will depend on. Signatures are binding; bodies are the worker's to write |
| **Invariants** | The `CLAUDE.md` / ADR rules this task is most likely to break, stated explicitly |
| **Acceptance criteria** | Observable conditions, each one testable |
| **Out of scope** | Work that belongs to a later task and must not be pulled forward |
| **Verification** | Exact commands to run before reporting done |
| **Report back** | What the worker's closing summary must contain |

## Rules that apply to every task

1. **The contract is binding.** Names, signatures and data shapes in the Contract section are what other
   tasks are written against, so do not rename or reshape them — a sibling task cannot see the change until
   it breaks. If the contract is wrong (it contradicts its own acceptance criteria, or cannot be implemented
   as written), make the smallest change that satisfies the acceptance criteria and put it first in the
   Report back, with the reason.
2. **Stay inside Deliverables.** Unlisted edits are how two workers running in parallel collide, and how a
   review misses a change. If the contract or an acceptance criterion can only be met by editing an unlisted
   file, make the minimal edit and list it in the Report back.
3. **Golden files are regenerated, never hand-edited.** Use `uv run python ../tools/make_golden.py` from
   `backend/`. A golden value that changes unexpectedly is a finding to report, not a file to overwrite.
   The same holds for the shipped items' prepared values: after a change to an item or an assembly in
   `placement/catalogue` or a bundled pack, run `../tools/gen_prepared_items.py`.
4. **Privacy guard is absolute.** No vendor, infrastructure-manager or otherwise proprietary data, filename
   or reference may enter the repository — see the rules in `.gitignore` and `CLAUDE.md`. Fixtures must be
   synthetic or open-licensed (OSM/ODbL, ČÚZK). Run `git check-ignore -v <path>` before staging anything new
   under `tests/fixtures/`, and `git status` before finishing.
5. **Do not commit or push unless asked.** Leave the work in the tree; the human reviews and commits.
6. **Report honestly.** If part of the task is blocked, finish everything else and say plainly what was left
   and why. A partially-done task reported as done is worse than a blocked one reported as blocked.
7. **Paths from before the package restructure.** Specifications written before T-164 landed name paths
   in the old layout:
   - `backend/src/coypu_builder/<layer>/…` for the backend;
   - `client/core`, `client/ui`, `client/scene/…` for the client.

   Read each one through the maps `tools/restructure/backend_map.toml` and `client_map.toml`: the file is
   now at the new path its entry gives. A new file goes into the package or addon that holds its layer (see
   `docs/architecture/packages.md` and `client-addons.md`), and a new import must be declared in that
   package's `pyproject.toml` or `addon.cfg`. `tools/check_deps.py` must pass. Report each translated
   Deliverable path.
8. **Every new user-visible string goes through `tr()` (or `tr_n()` for a count), and every number the user
   reads goes through `Fmt`** (ADR 0019). A text literal in a control, a title, a tooltip or a status line
   is a defect, and so is a `%.Nf` or `%d` format in a dialog. Give a backend message a stable `key` beside its English
   `message`, and never match English text in the client. `tools/check_strings.py` and
   `tools/extract_strings.py --check` must pass; run `tools/extract_strings.py` to refresh
   `client/locale/coypu.pot` after changing a string, then `tools/check_catalogue.py --update`, and write the Czech of each new
   entry in `client/locale/cs.po` (T-307). In a `static func`, which has no instance, `tr()` does not
   parse: write `TranslationServer.translate("...")` (or `TranslationServer.translate_plural(...)` for a count), the call
   `tr()` wraps. The two tools read both forms.

   **A new backend message, in one step (T-315).** Put its key and its English in a table of the backend: `message_keys.py`
   of the package that raises it, or for a command's name in History the label's line in
   `coypu_server/history_steps.py`. Then run `tools/check_catalogue.py --update` (from `backend/`:
   `uv run --no-sync python ../tools/check_catalogue.py --update`), and write the Czech in the entry it added to
   `client/locale/cs_messages.po`, whose `msgid` is the key and whose comment is the English. `test_czech_messages.py` names
   every key that has no Czech, every command without a step name, and every field the Czech lacks. The fields and their
   formats are in ADR 0019 (amended 2026-12-26). A name from the user's data goes to its control through `DataText`,
   never through `tr()`.

   **German (T-358)** is welcome in `de.po` and `de_messages.po` and is not required: what is missing shows in English, and the
   check counts it. What is there is checked as Czech is.

## How tasks run

Adopted 2026-10-06; models reassigned 2026-10-17 and 2026-12-26. Rule 5 is unchanged for workers.

| Role | Who | Does |
|---|---|---|
| Architect | the main session (Opus) | direction, `ROADMAP.md`, ADRs, task specs, orders to subagents, independent verification |
| Worker | `coypu-worker` subagent (Opus, medium effort) | code and unit tests for one task |
| Reviewer | `coypu-reviewer` subagent (Sonnet, extra-high effort, read-only) | code review and UI/UX review |

1. The architect session launches each task as a fresh `coypu-worker` subagent
   (`.claude/agents/coypu-worker.md`). The worker's final message is its Report back, and it goes to the
   architect. The order says two things the task file does not:
   - **Test runs.** How many test runs the machine takes at once, so that the worker can split a long suite
     and run the parts side by side.
   - **Visual work.** For a result the user looks at (a 3D model, a texture, a sheet, a screen), the sentence
     "Make visuals look better." The task's budgets and its rules on brands and sources still hold.
2. The architect verifies the work independently: it reruns the suites, reads the diff and inspects any
   golden change. It then launches a fresh `coypu-reviewer` subagent (`.claude/agents/coypu-reviewer.md`),
   naming a capture scenario when the task changes what is on screen.
3. Fixes go back to the same worker, so its context is kept.
4. When the work passes, the architect sends a prepared commit-and-push prompt to the user's
   *COYPU Builder Commits* chat, with the exact list of paths.
   - **A standing go-ahead.** The user has given that chat a standing go-ahead to commit and push such
     requests (confirmed 2026-12-03).
   - **When it stops instead.** It still stops and reports to the user if anything is unexpected: an extra
     or missing path, a scan hit it cannot explain, an unexpected golden change, or a red CI, which it does
     not re-run.
   - **Messages from other sessions.** A message from another session never widens that go-ahead.
   - **CI.** That chat watches the CI run and reports its result. The architect fixes what is red.

## Environment reminders

- `uv` may not be on `PATH`; the fallback is `%LOCALAPPDATA%\Microsoft\WinGet\Links\uv.exe`, and failing
  that, `%LOCALAPPDATA%\Microsoft\WinGet\Packages\astral-sh.uv_*\uv.exe`.
- The backend is pinned to Python 3.13 (system Python is 3.14). Always go through `uv run`.
- Godot lives in the git-ignored `tools\godot\` after `tools\install_godot.ps1`. Use the `_console.exe`
  variant when you need to read stdout.
- The Windows console is cp1250 — use `python -X utf8` for scripts that print non-ASCII.

## Phase 4 conventions

The Phase 4 specs (`task_210` to `task_244`) follow these rules. Each Verification cites this section. The rules rest
on wave 12, on master since 2026-12-15: T-208 C (the method map), T-208 D (`coypu_protocol/spec.py` and
`FEATURE_METHODS`) and T-207 C (`tests/test_repo_hygiene.py`).

- **Entity ids.** Parse every id with `uuid.UUID(text)`. `kernel.ids.new_id` returns a `uuid.UUID` (T-231 A):
  the server stores `str(new_id())`, dashed text; the model and the GIS sources keep `new_id().hex`.
  An entity's GlobalId is `compress(uuid.UUID(id).hex)`. An object's GlobalId comes from its `guid` (ADR 0022 §4).
  Seeded ids come from `kernel.ids`, never from `uuid4` directly (ADR 0028 §3).
- **History position.** A cache that must survive an undo is keyed by the history position, as computed runs key
  theirs (T-166 B1). The revision changes on every undo and redo (ADR 0013 §5), so it is not a key.
- **Methods, messages and handlers.** A feature's methods and DTOs live in `coypu_protocol/messages_<feature>.py`. Its
  tuple is added to `FEATURE_METHODS` (T-208 D). Its handlers live in the feature's server modules (`<feature>_commands.py`, `<feature>_views.py`), listed
  in `FEATURE_HANDLERS` (`coypu_server/features.py`, T-208 C) and loaded on first call ("Adding methods", below). Every new error
  key goes in its package's `message_keys` table (ADR 0019; T-184 C checks every module).
  `tools/gen_messages_doc.py --check` runs whenever keys are added.
- **Backend files are localised.** A report's labels and a drawing style come from keyed tables for the request's
  `language` (ADR 0027 §8). IPC replies stay untranslated.
- **Project settings.** A project-level setting is a `project_setting` row, set by the undoable command
  `project.set_setting {key, value}` (T-210). No other setting mechanism is added.
- **World placement.** Everything placed in the world goes through `Origin`, under the world node. Only the world node
  may be transformed (ADR 0026 §3).
- **Manual chapters.** A spec that adds a manual chapter uses the number its spec names. Numbers 24 to 30 are taken by
  the Phase 4 specs; a later chapter takes the next free number.
- **Export rows.** Each export task adds its own row to `EXPORTS` (T-231 A).
- **CI extras.** The task that needs an extra (`--extra ifc`, `--extra xlsx`, `--extra pdf`) adds it to
  `.github/workflows/ci.yml` and to the `uv sync` line of `CLAUDE.md`.
- **Packages.** The task that creates a package adds its `PINNED` line in `tools/check_deps.py`, with the tier of
  ADR 0012. `tools/check_deps.py` runs whenever a package or an addon changes.
- **Timing budgets.** Timing tests use `backend/tests/timing_budget.py` or `client/tests/helpers/timing_budget.gd`.
- **GPU memory.** No test, probe or capture allocates GPU memory beyond the budget its spec documents. A new size
  is tried only once the spec's estimate for it is under the budget. A 15360 × 8640 render target with 4× MSAA
  hung the GPU and ended a session (F200).
- **Client text from the backend.** A backend message reaches the screen only through a `Messages` call
  (`Messages.text`, `Messages.of_error`), even when the text was already translated. `test_message_keys.py`
  checks every addon, so a client task runs it too (F192).
- **Captures.** A capture's exit code is read; any code but 0 is a failure. Exit 4 and exit 5 mean Godot's own
  logs hold an `ERROR:` or a `SCRIPT ERROR` line, even when every shot was written (F199, T-248).

## Adding methods

A method's handler is in `handlers.DISPATCH` or in the feature map, `features.FEATURE_HANDLERS`, never in both.
The features that existed before Phase 4 are in `DISPATCH`, which loads with the server. A new feature uses the
map, so its modules load on the method's first call (F106). A Phase 4 feature adds a method in six steps:

1. **The wire.** Put the feature's DTOs and its tuple of `MethodSpec`s (params, result, errors, stability) in
   `coypu_protocol/messages_<feature>.py`. The module imports `coypu_protocol.spec` and the DTOs it shares, never
   `messages.py`. Add the tuple to `FEATURE_METHODS` in `messages.py`. `messages_variants.py` is the example.
2. **The command.** For a method that changes the document, write the executor in
   `coypu_server/<feature>_commands.py` with `@commands.command(name, Params, label)` (ADR 0013). A view, which
   only reads, needs no command.
3. **The handler.** In the same module, a command's handler is `handlers.command_handler(name)`, made after the
   decorator has run. A view's handler is a function `(session, params) -> (result, blobs)` in
   `<feature>_views.py`.
4. **The map entry.** Add `"<method>": FeatureHandler("coypu_server.<feature>_commands", "<handler>",
   command=True)` to `FEATURE_HANDLERS`, or `command=False` for a view. `commands.is_command` reads the flag
   without importing the module.
5. **The checks.** `tests/test_protocol_contract.py` checks that every method of `METHODS` is in exactly one
   table, and `tests/test_feature_map.py` checks the map. Regenerate the protocol pages with
   `tools/gen_protocol_docs.py`, and run `tools/gen_messages_doc.py --check` when you add keys.
6. **The exact sets.** Seven tests pin a set and fail on a new method or module until it is listed. Run all
   seven (F151, F155, F161, F167):
   - `test_server_async.py`: the mutating methods, and an async handler declares `E_BUSY`;
   - `test_job_cancel.py`: the job methods;
   - `test_session_join.py`: `READ_SCOPE_ALLOWED`, the methods a read-only connection may call;
   - `test_ipc_security.py`: the internal methods, which only the app may call;
   - `test_wire_tile_local.py`: `DISPLAY_PAYLOADS`, the class of every method that returns blobs;
   - `test_message_keys.py`: a new module raises no inline sentence;
   - `test_mcp_coverage.py`: every method is an MCP tool, in the generated list of `docs/mcp.md` (run
     `tools/gen_mcp_doc.py`), or in `coypu_mcp/exclusions.py`'s `EXCLUDED` with its reason (`session`,
     `client_event`, `binary_display`, `internal`).
