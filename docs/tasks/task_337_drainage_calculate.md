# T-337 — Calculate drainage with one button (backend, client)

**Milestone:** Phase 4, interoperability. **Depends on:** T-336, T-339, and a release of COYPU Designer with the command of contract 1. **ADR:** 0033 §6, 0025 §7 (the same pattern for the offline renderer). **Estimate:** S to M, one worker.

## Context

**What the user gets:** *Calculate* sends the network to COYPU Designer in the background and shows the result a moment later, without a file dialog.

## Preconditions

T-336's files. `io-render`'s `discovery.py` and `process.py` find and run a program of the user's with a deadline. Until Designer has its command, the task can be built and tested against the stand-in of the tests, but it is not done until it has run with the real program.

## Deliverables

`io-designer/{discovery,process}.py`; the job `drainage.calculate` and the read `designer.status`; the setting and the button; the drainage and troubleshooting chapters (en, cs); tests with a stand-in program.

## Contract

1. **Designer's command line**, which its repository implements:

       coypu-designer --version --json                    → {"name", "version", "reads": ["coypu/drainage_request/1"], "writes": ["coypu/drainage_result/1"]}
       coypu-designer drainage calculate <request> --out <result> [--file <calculation>]   # with --file: calculated in that file with its settings, and saved
       coypu-designer open <calculation> [--request <request>]                             # Designer's window; with a request it shows what has changed
       exit code 0: written; 1: could not calculate, the result says why; 2: the request was refused; the reason as one line on stderr

2. **Finding it**: the user's setting, then `COYPU_DESIGNER`, then the `PATH`, then its usual install folders. `designer.status` gives the version, what it reads and writes, or the reason it cannot be used and where it was looked for.
3. **The job** first builds the corridors and runs `drainage.areas` with its last parameters where they are missing or out of date, since a request and the state of its result need them (T-336, contract 2). It then writes the request to a folder of its own under the app's cache, runs the program without a shell, reads the result by T-336's reader and stores it as `drainage.import_result` does, with the calculation linked (T-339), one undo step named *Calculate drainage*. Deadline 120 s, cancel within 1 s, the process and its children ended. A result that comes after the document has moved on is
   stored and shown with the state its token gives: out of date, or not known until the areas are run again.
4. **Client.** *Calculate* in the Drainage group, with progress and *Cancel*. Without Designer it says so in one sentence, with the two ways out: choose the program, or export the file. Automatic runs after each change are a switch, off by default.
   *Open in Designer* on a linked calculation starts its window, detached, with the present request.

## Invariants

- Only a program the user chose or installed is run. A path from a project, a pack or a result never is, and the setting is not part of a project. An assistant's connection without write access cannot start it.
- No personal data in the request, the log or an error.

## Acceptance criteria

1. With the stand-in: success, codes 1 and 2, a crash, no answer, a half-written and a hostile result, output that fills both pipes, a cancel. No process is left behind on Windows and Linux.
2. The result by button equals the result by file, byte for byte in the document.
3. Paths with spaces and non-ASCII letters.
4. One run and one *Open in Designer* with the real program on the example project, with its version in the report.
5. A round of edit, *Calculate* and shown result for 200 links: at most 2 s beside the program's own time.

## Out of scope

Installing or updating Designer.

## Verification

The exchange, process, job-cancel and security tests, the client's tests, the hygiene tests.

## Report back

Which versions were run; what the user sees for each failure.
