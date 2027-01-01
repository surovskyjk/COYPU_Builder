"""Command-line entry point: `coypu-builder-backend <command>`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import faulthandler
import json
import os
import secrets
import signal
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime

from coypu_kernel import ids
from coypu_protocol import PROTOCOL_VERSION
from coypu_protocol.build_version import build_version

ID_SEED_VARIABLE = "COYPU_BUILDER_ID_SEED"  # a test's seed of the served backend's ids (ADR 0028 §3)
SHUTDOWN_DEADLINE_S = 15.0  # the shutdown after stop has this long; then the backend ends itself (T-158)
EXECUTOR_WAIT_S = 10.0  # the default executor's bounded wait, inside the deadline (T-158)
DEADLINE_EXIT_CODE = 3  # "stopped by the shutdown deadline"; a clean stop exits 0
REPORT_WAIT_S = 2.0  # how long the deadline waits for its report (stderr may be a pipe nobody reads)


class ShutdownDeadline:
    """Ends the backend when the shutdown after stop takes longer than `seconds` (T-158).

    The timer is a daemon thread, so it fires even while the event loop is blocked. Expiry writes one stderr
    line, every thread's stack (frames only, never a local, so never the token), removes this backend's
    discovery record and exits with `DEADLINE_EXIT_CODE`. A clean stop calls `cancel`."""

    def __init__(
        self, pid: int, seconds: float = SHUTDOWN_DEADLINE_S, *, exit_fn: Callable[[int], None] = os._exit
    ) -> None:
        self._pid = pid
        self._seconds = seconds
        self._exit = exit_fn
        self._timer: threading.Timer | None = None
        self._armed_at = 0.0
        self._lock = threading.RLock()  # arm() may run in a signal handler on the thread that holds it

    def arm(self) -> None:
        """Start the timer once; later calls (a second signal, the parent watchdog) change nothing."""
        with self._lock:
            if self._timer is not None:
                return
            self._armed_at = time.monotonic()
            self._timer = threading.Timer(self._seconds, self._expire)
            self._timer.daemon = True
            self._timer.start()

    def remaining(self) -> float:
        """Seconds left before the deadline; the full span when it is not armed."""
        if self._timer is None:
            return self._seconds
        return max(0.0, self._seconds - (time.monotonic() - self._armed_at))

    def cancel(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()

    def _expire(self) -> None:
        # The report runs on its own thread: a stderr that nobody reads (a full pipe) must not keep the
        # backend alive. The deadline waits at most REPORT_WAIT_S for it, then removes the record and exits.
        reporter = threading.Thread(target=self._report, name="coypu-shutdown-report", daemon=True)
        reporter.start()
        reporter.join(REPORT_WAIT_S)
        with contextlib.suppress(Exception):
            from coypu_protocol.discovery import remove_record

            remove_record(self._pid)
        self._exit(DEADLINE_EXIT_CODE)

    def _report(self) -> None:
        sys.stderr.write(f"shutdown took longer than {self._seconds:g} s; thread stacks follow\n")
        sys.stderr.flush()
        faulthandler.dump_traceback(file=sys.stderr, all_threads=True)


def _pid_argument(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a process id: {text!r}") from None
    if value <= 0:
        raise argparse.ArgumentTypeError(f"not a process id: {text!r}")
    return value


class _VersionAction(argparse.Action):
    """`--version` (T-343). argparse's own takes the text ready made, and every command would then ask git."""

    def __call__(self, parser: argparse.ArgumentParser, *_args: object) -> None:
        print(f"{parser.prog} {build_version()} (protocol {PROTOCOL_VERSION})")
        parser.exit()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="coypu-builder-backend")
    parser.add_argument("--version", action=_VersionAction, nargs=0, help="print the version and exit")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="parse a LandXML file and print an alignment summary")
    inspect.add_argument("path")
    inspect.add_argument(
        "--crs", default=None, help="project CRS (EPSG code, WKT or PROJ string); default: from file"
    )
    inspect.add_argument(
        "--spacing", type=float, default=100.0, help="frame table spacing in metres for the summary"
    )

    envelope = sub.add_parser(
        "envelope", help="write the corridor buffer polygon of a LandXML file as GeoJSON or Shapefile"
    )
    envelope.add_argument("path")
    envelope.add_argument("-o", "--output", required=True, help="output file; .geojson/.json or .shp")
    envelope.add_argument("--buffer", type=float, default=250.0, help="half-width in metres")
    envelope.add_argument(
        "--alignment", action="append", default=[], metavar="NAME", help="alignment name; repeatable"
    )
    envelope.add_argument("--from", dest="station_from", type=float, default=None, help="start station [m]")
    envelope.add_argument("--to", dest="station_to", type=float, default=None, help="end station [m]")
    envelope.add_argument("--cap", choices=("round", "flat"), default="round")
    envelope.add_argument(
        "--epsg", type=int, default=None, help="output EPSG; default 4326 (GeoJSON) or the project CRS (.shp)"
    )
    envelope.add_argument(
        "--crs", default=None, help="project CRS (EPSG code, WKT or PROJ string); default: from file"
    )

    envelope.add_argument("--force", action="store_true", help="overwrite existing output files")

    from coypu_cli.cuzk import add_cuzk_parser

    add_cuzk_parser(sub)

    from coypu_cli.landxml import add_landxml_parser

    add_landxml_parser(sub)

    from coypu_cli.build import add_build_parser
    from coypu_cli.export import add_export_parser

    add_build_parser(sub)
    add_export_parser(sub)

    from coypu_cli.report import add_report_parser

    add_report_parser(sub)
    from coypu_cli.references import add_references_parser  # T-312

    add_references_parser(sub)

    from coypu_cli.check import add_check_parser

    add_check_parser(sub)

    from coypu_cli.ifc import add_ifc_parser

    add_ifc_parser(sub)

    serve = sub.add_parser(
        "serve",
        help="run the IPC server (creates its own session token; see docs/protocol/attach.md)",
    )
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument(
        "--exit-with-parent",
        type=_pid_argument,
        default=None,
        metavar="PID",
        help="stop cleanly, removing the discovery record, once process PID is gone",
    )
    return parser


def _discovery_warning(exc: BaseException) -> str:
    """One stderr line for a discovery failure; never contains the token."""
    return f"warning: discovery record skipped, attach mode unavailable ({exc})"


def _startup_line(port: int, pid: int, token: str, record_path: str) -> str:
    """The one line `serve` prints on stdout. The token is only included when stdout is not a terminal (a
    pipe to a supervising client), so a manual run never shows the secret on screen."""
    line: dict[str, object] = {"port": port, "pid": pid, "protocol": str(PROTOCOL_VERSION)}
    if sys.stdout.isatty():
        line["discovery"] = record_path
    else:
        line["token"] = token
    return json.dumps(line)


def _load_plugins() -> None:
    """Import the allow-listed reader and provider plugins at startup (ADR 0010). Problems go to stderr,
    never stdout, which carries the startup line; a bad plugin never stops the backend."""
    from coypu_io_gis.sources.registry import plugin_report

    infos, warnings = plugin_report()
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr, flush=True)
    for info in infos:
        if info.state == "failed":
            print(f"warning: plugin '{info.name}' failed to load ({info.error})", file=sys.stderr, flush=True)


async def _serve(port: int, parent_pid: int | None = None, deadline: ShutdownDeadline | None = None) -> None:
    from coypu_protocol.discovery import DiscoveryRecord, live_records, remove_record, write_record
    from coypu_server import warm_up
    from coypu_server.app import serve as ws_serve
    from coypu_server.app import shutdown_store_work

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    pid = os.getpid()
    if deadline is None:
        deadline = ShutdownDeadline(pid)

    def request_stop(*_: object) -> None:
        deadline.arm()  # starts the deadline's own thread, which runs even if the loop stays blocked
        loop.call_soon_threadsafe(stop.set)

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        number = getattr(signal, name, None)
        if number is not None:
            signal.signal(number, request_stop)
    if sys.platform != "win32":
        # `kill -USR1 <pid>` writes every thread's stack to stderr; the backend keeps serving (T-158).
        faulthandler.register(signal.SIGUSR1, all_threads=True)

    _load_plugins()
    token = secrets.token_urlsafe(32)
    server = await ws_serve(port=port, token=token)
    warned = False

    def discovery_failed(exc: BaseException) -> None:
        # A discovery failure (unwritable or unsafe runtime directory) only costs external attach: the
        # supervising client gets the token over the pipe, so the server keeps serving. Warn once.
        nonlocal warned
        if not warned:
            warned = True
            print(_discovery_warning(exc), file=sys.stderr, flush=True)

    watchdog: asyncio.Task | None = None
    try:
        try:
            live_records()  # sweeps the records of backends that died without cleaning up
        except OSError as exc:
            discovery_failed(exc)
        bound_port = server.sockets[0].getsockname()[1]
        record = DiscoveryRecord(
            port=bound_port,
            pid=pid,
            protocol=str(PROTOCOL_VERSION),
            backend_version=build_version(),
            token=token,
            started_at=datetime.now(UTC).isoformat(),
        )
        try:
            record_path = str(write_record(record))
        except OSError as exc:
            record_path = ""
            discovery_failed(exc)
        print(_startup_line(bound_port, pid, token, record_path), flush=True)
        warm_up.start()  # after READY: deferred imports load behind the first requests (T-201)
        if parent_pid is not None:
            from coypu_server.watchdog import watch_parent

            watchdog = asyncio.create_task(watch_parent(parent_pid, request_stop))
        await stop.wait()
    finally:
        if watchdog is not None:
            watchdog.cancel()
        try:
            remove_record(pid)
        except OSError as exc:
            discovery_failed(exc)
        server.close()
        await server.wait_closed()
        shutdown_store_work()  # after the connections have ended, so their store deletions are queued
        # A job still running after this bound is left to the deadline's dump; asyncio.run would otherwise
        # wait up to five minutes for it (T-158).
        await loop.shutdown_default_executor(min(EXECUTOR_WAIT_S, deadline.remaining()))


def utf8_streams() -> None:
    """stdout and stderr write UTF-8 when they are a file or a pipe (F289): a legacy console code page lacks
    characters the commands print (an arrow, a diacritic), and an output redirected on Windows would get that
    code page. A console keeps its own encoding."""
    for stream in (sys.stdout, sys.stderr):
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        try:
            console = stream.isatty()
        except (OSError, ValueError):
            continue
        if not console:
            stream.reconfigure(encoding="utf-8", errors=stream.errors)


def one_blas_thread() -> None:
    """Tell the linear algebra libraries to use one thread, before anything loads them (T-326). NumPy and
    SciPy each bring one, and each reserves about 40 MB for every processor core, which Windows counts as the
    backend's memory although it is hardly touched. The backend's matrices are small, and its own threads and
    child processes share the work. The variables pass to the child processes; one that is set stays."""
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ.setdefault(name, "1")


def main(argv: list[str] | None = None) -> int:
    one_blas_thread()
    utf8_streams()
    args = build_parser().parse_args(argv)
    if args.command == "inspect":
        from coypu_cli.inspect import run_inspect

        return run_inspect(args.path, crs=args.crs, spacing=args.spacing)
    if args.command == "envelope":
        from coypu_cli.envelope import run_envelope

        return run_envelope(
            args.path,
            args.output,
            args.buffer,
            args.alignment,
            args.station_from,
            args.station_to,
            args.cap,
            args.epsg,
            args.crs,
            args.force,
        )
    if args.command == "cuzk":
        from coypu_cli.cuzk import run_cuzk

        return run_cuzk(args)
    if args.command == "landxml":
        from coypu_cli.landxml import run_landxml_export

        return run_landxml_export(args)
    if args.command == "build":
        from coypu_cli.build import run_build

        return run_build(args)
    if args.command == "export":
        from coypu_cli.export import run_export

        return run_export(args)
    if args.command == "report":
        from coypu_cli.report import run_report

        return run_report(args)
    if args.command == "references":
        from coypu_cli.references import run_references

        return run_references(args)
    if args.command == "check":
        from coypu_cli.check import run_check

        return run_check(args)
    if args.command == "ifc":
        from coypu_cli.ifc import run_ifc

        return run_ifc(args)
    if args.command == "serve":
        seed = os.environ.get(ID_SEED_VARIABLE)
        if seed:  # the app's backend is seeded only under a test (ADR 0028 §3)
            ids.set_process_source(ids.seeded_source(seed))
        from coypu_server import full_speed

        full_speed.keep_full_speed()
        deadline = ShutdownDeadline(os.getpid())
        try:
            asyncio.run(_serve(args.port, args.exit_with_parent, deadline))
        finally:
            # asyncio.run also waits for the default executor, so the deadline covers that wait too.
            deadline.cancel()
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
