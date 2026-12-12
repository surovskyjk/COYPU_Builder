# T-200 — Backend correctness and stable timing tests

**Milestone:** P3 polish. **Depends on:** integration 7.
**ADRs:** 0013 (commands, groups and history), 0018 (corridors), 0017 (computed runs), 0021, 0012.

## Context

The reports of T-170 B2a, T-183, T-187, T-197 and integrations 5–6 found backend defects and timing tests that
fail under machine load. CI runs on shared runners, so a test that assumes a quiet machine is a defect too.
This task fixes them together. It changes no client file except where a test fixture needs it.

## Deliverables and contract

1. **Grouped commands and the corridor.**
   - Only a single commit appends its spans to `project.corridors` builds today. Commands inside a `group`
     block get their live checks, but their spans are not appended.
   - Append the union of the group's spans once, when the group closes. Do it in the same place the single
     commit does it, so there is one code path.
2. **`content_snapshot`.**
   - Find what `content_snapshot` is used for (undo, redo, variant copy, content keys) and what it must hold
     for that.
   - Issue notes are document changes made by commands, so the snapshot holds them when its users need them.
   - Rule packs are not part of the document (ADR 0021): they stay out, and the reason goes in a docstring.
   - Report what you found and what you changed.
3. **Computed runs.**
   - Today a second "Compute runs" adds new runs beside the stale ones.
   - A compute for the same design, trainset and direction replaces that combination's earlier computed runs,
     stale or not, in the same history entry. Imported runs are never replaced.
   - One undo brings the earlier runs back.
4. **DXF base maps.**
   - A DXF base map is parsed again on every project open. Cache the parsed result, keyed by the file's
     SHA-256, the way the other sources' readings are kept. A reopen with an unchanged file does not parse it.
   - `dxf_survey` reads `height_attribute` but lists it as unread. Correct the list.
   - T-183's hide-layer test never calls undo. Make it undo and check the restored state.
5. **Project lock on Windows.**
   - `test_project_open_lock::test_a_save_waiting_on_a_guard_does_not_block_a_cheap_request` failed under load
     with `PermissionError` WinError 32 on the `.lock.guard` file.
   - `test_project_lock_race::test_four_processes_racing_for_one_stale_lock_leave_one_holder_each_round` fails
     about one run in three under load.
   - Find out whether these are product defects: a guard file opened without delete sharing, or a missing
     retry on a sharing violation. Fix the product if so, and say why the test was right. Fix only the test if
     the product is right, and say why.
6. **Timing tests that assume a quiet machine.** These keep their budgets. Each asserts on the median and on at
   least 90 % of the samples, like batch 5's CI fix, instead of the single worst sample:
   - `test_track_mesh_budgets_over_ipc`;
   - the variant create and undo budget;
   - `test_solving_with_components_on_kralupy_meets_the_budget`, the turnout and scissors budgets;
   - `test_the_ghost_budget_in_process`;
   - `test_commit_budget_over_ipc_and_in_process`, if it is not already done.

   A test that measures one long operation, not repeated samples, may repeat it at most 5 times and assert on
   the median.
7. **The restructure maps.** `tools/restructure/apply_client.py --check` reports 36 unmapped files and 1 dead
   entry, and CI does not run it. Say in `tools/restructure/README.md` that the maps record the P2.M0
   restructure and are no longer maintained. Remove nothing.

## Acceptance criteria

1. A group of two design edits appends both spans to the corridor builds. A named test fails when the group
   append is removed.
2. Item 2's findings are reported, with a test for each change.
3. Two computes in a row leave one set of computed runs, and one undo restores the first set. An imported run
   survives both.
4. A reopen does not parse an unchanged DXF: a spy counts zero parses. A changed file is parsed once.
5. Each lock test passes 30 runs in a row while another process keeps the CPU busy, either from the product
   fix or from the test fix, with the reason reported.
6. Each timing test in item 6 passes 20 runs in a row under the same CPU load, and still fails when its
   operation is made 3× slower by a mutant.
7. The full backend suite passes, along with ruff, `check_deps`, the protocol docs check and the golden check.

## Out of scope

- Client changes, except a test fixture.
- New features.
- Changing any budget's value.
