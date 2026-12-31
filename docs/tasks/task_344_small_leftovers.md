# T-344: Small flaws left over from the pull requests of December

**Milestone:** P4.M4. **Depends on:** T-326, T-342, T-343. **ADRs:** 0014 §3, 0019. **Beside it:** the redesign of the interface, which
owns every change of layout.

## Context

The texts of pull requests 7 to 13 and 16 to 18 name small flaws that were found and not repaired. The user asked for the first one, and
for the other small ones with it: **Ctrl+S in a read-only project answers in English in the Czech interface.** Any other refused
change does the same, and so do the warnings of the open, which stand under *Project warnings*.

## Preconditions

- An error on the wire carries a key and named values (ADR 0019), and the client shows it through `Messages`.
- `ProjectInfoResult.warning_refs` is on the wire since T-184 C. The backend left it empty.

## Deliverables

- `backend/packages/document/src/coypu_document/lock.py` (the holder's time as a value)
- `backend/packages/server/src/coypu_server/`: `handlers.py`, `app.py`, `session.py`, `recovery_handlers.py`, `design_commands.py`,
  `input_checks.py`, `message_keys.py`, `plain_messages.py`
- `client/addons/coypu_core/core/messages.gd`, `session.gd`; `client/addons/coypu_shell/ui/shell/project_files.gd`
- `client/locale/cs_messages.po`, `client/locale/coypu.pot`, `docs/protocol/messages.md`
- Tests: `backend/tests/test_project_open_lock.py`, `test_input_refusals.py`, `test_references.py`, `test_imagery_providers.py`,
  `test_recovery.py`, `test_items_assemblies.py`;
  `client/tests/unit/test_messages.gd`, `test_station_field.gd`, `test_project_follow.gd`,
  `test_layers_basemap.gd`; `client/tests/integration/test_read_only_start_live.gd`,
  `test_supervisor_pipes.gd`, `test_terrain_field.gd`

## Contract

1. **The refusal.** `E_READ_ONLY` keeps its code and gets a key by its reason, `project.read_only_<reason>`: `for_reading`, `file`,
   `folder`, `lock_busy`, `locked` (values `pid`, `host`, `user`, `since`) and `locked_unknown`. Each has the value `name`. The sentence says
   why, and that a save under another name gives a copy to work in. It no longer names the protocol's method.
2. **The open's warnings** have the same reasons, `open.read_only_<reason>`, and `open.stale_lock` for a lock that is taken over. Their
   English is unchanged.
3. **`warning_refs`** of `project.open`, `project.get` and `project.save` stands beside `warnings`, one reference for each sentence. A
   sentence raised as plain English has an empty key and is shown as it is.
4. **The client** reads a project's warnings with `Messages.warnings_of(state)`.
5. **Tests that failed by chance or by machine** hold what they held before:
   - F574: the stand-in for the imagery service counted a request as running after its answer had left, so a fast client seemed to run
     five at once;
   - F576: `test_station_field` left a decimal separator set for the suites after it;
   - F584: three cases of `test_references` and one of `test_input_refusals` failed for a user called `root`, and
     `test_supervisor_pipes` where `uv` prints a warning about `UV_NATIVE_TLS`.
   - F596, found by this pull request's first run on GitHub: `test_layers_basemap` left its base map in the project, so the sheet dialog of
     `test_viewport_inspector` was 88 px higher when it ran later. The order of the suites differs from run to run;
   - F597, found the same way: `test_the_starter_mast_assembly_stands_on_its_foundation` took the first assembly that the file system
     listed, which is not always the mast;
   - F598, found the same way: `test_busy_is_retried_with_backoff` allowed a wait of 100 ms to end 10 ms early, but a scene timer may
     end early by one whole frame. The test measures its longest frame and allows that, at most half the wait.

## Invariants

- The backend's English stays a complete sentence for a client without the catalogue.
- The project's behaviour does not change: what is refused, and when, is as before.

## Acceptance criteria

1. With the app in Czech, Ctrl+S in a project opened with `--read-only` answers in Czech, and so does an edit.
2. The warning of a read-only open is Czech in *Project warnings*.
3. The five kinds of reason give five keys on the wire, each with a Czech sentence.
4. The tests of contract 5 pass for the user `root`, with `UV_NATIVE_TLS` set, and under load.

## Out of scope

Left for a decision or for a task of their own:

- F575 (a video from the cab shows no cab), F578 (keys for the desk), F580 (load a run again after an edit): new behaviour.
- F579 (the manual's pictures of the VR panel): the redesign changes the panel.
- F572, F593, F594, F577: need a headset, a graphics card or a cause that is not known.
- F582 (one search for the nearest place): works today, slower than it could.
- F585 to F589: tasks T-331 and T-335.
- The warnings of single sources on opening (read differently, not available): still English, about ten sentences.
- After *Save As…* from a read-only project the warning of its open stays under *Project warnings* until the next open, and a stale lock that
  a save takes over is not said on screen. Both are older than this task.

## Verification

From `backend/`: the suites named above, `tests/test_message_keys.py`, `test_plain_messages.py`, `test_czech_messages.py`,
`test_project_lock.py`, `test_recovery.py`, `test_replaced_project_file.py`, and the gates of `ci.yml`. Then the client suites named above
through `tools/run_client_tests.py`, with those of the file workflow.

## Report back

What was left out, and which tests ran where.
