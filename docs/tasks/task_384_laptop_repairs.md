# T-384: The repairs of 27 December, carried into the redesigned app

**Milestone:** P4.M4. **Depends on:** T-326 to T-330, T-336, T-340 to T-344, and the redesign up to T-359. **Beside it:** T-360 (Trains)
and T-361 (Timetable), which stand on the same base.

## Context

The pull requests 7 to 13, 16 and 17 were reviewed a second time on 27 December. The repairs of that review were made on one computer
and never pushed, and the pull requests were merged on 28 December without them. The repairs are now on the branch
`claude/local-2026-12-27-review-fixes` (`b11e8890`): 29 commits and 10 merges. That branch lacks later work, so it is not merged and no
file is copied from it. Each commit is looked at by itself and carried over where it is still needed.

## Deliverables

One pull request for each part, each on the one before, the first on T-359:

| Part | What | Commits |
|---|---|---|
| A | Unsaved work and recovery (T-326, T-342, T-343) | de287be6, 83b8f91b, d493d602, b11e8890 |
| B | Drainage (T-330, T-336 part 1) | c8f6fab9, 1f72d13e, c94486d3, 64964390 |
| C | Live figures with the cant a run was designed for (T-328) | f7f8449b |
| D | Permitted speed in the cab (T-327) | 8aaff5ab, 359e3124 |
| E | The table in VR (T-340) | e3d8ec57, 1f30554c |
| F | Features that meet | 927d90ac, 3a4e7a14 |
| G | Tests | af104fcb, 56a91e72, 7405bde8, 327a7f8e, e472778c, 5627a77a |
| H | Smaller repairs | d0e2f894, e14179be |
| I | Specifications and findings | c2839d0f, 2fd388bd, 254467c3, 0e154ab0 |

The paths of each part are those of its commits, the catalogues in `client/locale` and the generated documents.

## Contract

1. **Behaviour from the repair, look from the redesign.** Words, units, colours and states follow the COYPU manual and T-345 to T-359: the
   *backend* is the *calculation service* on screen, for example. Names on the wire and in the code are those of the repair.
2. **Newer work wins where both changed the same thing**, and the repair is fitted to it. Where the repair's rule is the stronger one, it
   replaces the newer one, and the pull request says so.
3. **Every new text** is in English, Czech and German.
4. **Nothing is carried over twice.** A commit whose content is on the base already is named as such.
5. **Numbers.** The specifications of the branch with the numbers T-346 to T-349 become T-380 to T-383, since the redesign took those
   numbers. The findings keep F599 to F608.

## Invariants

- No branch named `claude/local-2026-12-27*` is changed or deleted.
- A project file, a recovery copy and a wire message of today's Builder stay readable.

## Acceptance criteria

1. Every test that a commit added or changed is in the suite of its part and passes, or the pull request says why it is not there.
2. At the end, every line that the branch has over master is either in the last part, or its absence is explained in the closing table.
3. The gates of `ci.yml` pass in every part.

## Out of scope

- The pictures of the manual (21ea050a, e4f5db2f): they show the interface before the redesign, and new ones are taken.
- `ROADMAP.md`: its rows are proposed in the pull requests.

## Verification

From `backend/`: the suites that the part touches, and the gates of `ci.yml`; then the client suites that it touches through
`tools/run_client_tests.py`. The whole suites run on the last part.

## Report back

For each part: what was carried over, what was not and why, and which tests ran.
