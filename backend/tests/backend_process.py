"""Spawning a real backend process for the tests, and reading how it ends (T-158).

A backend that is still running `timeout` seconds after its stop signal gets SIGUSR1 on POSIX (`serve`
registers a stack dump for it), one second to write the dump, and a kill. The failure message then carries
its stderr with the given secrets redacted. The backend never prints its token to stderr, so the redaction is
a second line of defence.

Exit code 3 is the shutdown deadline (`coypu_cli.__main__.DEADLINE_EXIT_CODE`): the backend stopped itself
after 15 s and wrote its thread stacks to stderr. That is reported as a warning, not a failure, so CI stays
green while the dump is collected.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
import warnings
from collections.abc import Iterable, Sequence
from pathlib import Path

ON_WINDOWS = sys.platform == "win32"
DEADLINE_EXIT_CODE = 3  # the same value as coypu_cli.__main__.DEADLINE_EXIT_CODE
DEFAULT_TIMEOUT_S = 30.0
STACK_DUMP_WAIT_S = 1.0
_SERVE = ["-m", "coypu_cli", "serve", "--port", "0"]
_NO_WARM_UP_PROGRAM = """
import sys
from coypu_cli import __main__ as cli
from coypu_server import warm_up

warm_up.start = lambda *_: None
sys.exit(cli.main(["serve", "--port", "0"]))
"""
SERVE_WITHOUT_WARM_UP = [sys.executable, "-c", _NO_WARM_UP_PROGRAM]
"""For a test of the SIGUSR1 stack dump. `faulthandler` reads the frames of other threads without stopping
them. While the warm-up thread (T-201) starts or runs, the dump can stop at it or end the process with a
segmentation fault."""


def spawn_backend(runtime_root: Path, command: Sequence[str] | None = None) -> subprocess.Popen:
    """Start a backend (`serve --port 0` unless `command` says otherwise) with its discovery records under
    `runtime_root`, and with no token in its environment.

    Its stderr goes to an anonymous file, not a pipe: a stack dump larger than a pipe buffer would block the
    backend's write until the test read it, and a backend blocked that way cannot reach its exit. Read it with
    `read_stderr`."""
    env = dict(os.environ)
    env.pop("COYPU_BUILDER_TOKEN", None)
    env.pop("COYPU_BUILDER_HOME", None)  # the folders below are this test's own, not the session's home
    for name in ("LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME", "USERPROFILE"):
        env[name] = str(runtime_root)
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if ON_WINDOWS else 0
    argv = list(command) if command is not None else [sys.executable, *_SERVE]
    stderr_file = tempfile.TemporaryFile(mode="w+b")
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=stderr_file,
        env=env,
        text=True,
        creationflags=flags,
    )
    proc.stderr_file = stderr_file  # type: ignore[attr-defined]
    return proc


def read_stderr(proc: subprocess.Popen) -> str:
    """Everything `proc` has written to stderr so far (the whole of it once the process has ended)."""
    stderr_file = proc.stderr_file  # type: ignore[attr-defined]
    stderr_file.seek(0)
    return stderr_file.read().decode("utf-8", errors="replace")


def close_backend(proc: subprocess.Popen) -> None:
    """Kill `proc` if it still runs, reap it and close its streams."""
    if proc.poll() is None:
        proc.kill()
    proc.wait()
    if proc.stdout is not None:
        proc.stdout.close()
    proc.stderr_file.close()  # type: ignore[attr-defined]


def stop_cleanly(proc: subprocess.Popen) -> None:
    """The stop signal `serve` handles as a clean stop: CTRL_BREAK on Windows, SIGTERM on POSIX."""
    proc.send_signal(signal.CTRL_BREAK_EVENT if ON_WINDOWS else signal.SIGTERM)


def redact(text: str, secrets: Iterable[str]) -> str:
    """`text` with every non-empty secret replaced, so a failure message never shows a token."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "<redacted>")
    return text


def _stuck_report(proc: subprocess.Popen, timeout: float, secrets: Iterable[str]) -> str:
    if not ON_WINDOWS:
        with contextlib.suppress(OSError):
            proc.send_signal(signal.SIGUSR1)
        time.sleep(STACK_DUMP_WAIT_S)
    proc.kill()
    proc.wait()
    stderr = read_stderr(proc)
    return (
        f"the backend was still running {timeout:g} s after its stop signal; it was killed.\n"
        f"its stderr (thread stacks, when POSIX SIGUSR1 reached it):\n{redact(stderr, secrets)}"
    )


def finish_backend(
    proc: subprocess.Popen,
    *,
    timeout: float = DEFAULT_TIMEOUT_S,
    secrets: Iterable[str] = (),
) -> int:
    """Wait for `proc` to end after `stop_cleanly` and return its exit code.

    Exit code 3 is returned with a warning that names the shutdown deadline. A backend still running after
    `timeout` seconds raises `AssertionError` whose message carries its redacted stderr."""
    secrets = tuple(secrets)
    try:
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        raise AssertionError(_stuck_report(proc, timeout, secrets)) from None
    if code == DEADLINE_EXIT_CODE:
        warnings.warn(
            "the backend stopped by the shutdown deadline (exit 3); its thread stacks are on its stderr",
            stacklevel=2,
        )
    return code
