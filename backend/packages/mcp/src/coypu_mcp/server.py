"""`coypu-builder-mcp`: the MCP server over stdio (ADR 0010, decision 6; T-146).

It is a client of the IPC protocol. Its tools and resources are the curated table in `tools.py`, and its
backend is attached or spawned by `link.py`. stdout belongs to MCP's transport: every diagnostic goes to
stderr.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import os
import signal
import sys
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import anyio
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from coypu_mcp import __version__, tools
from coypu_mcp.link import (
    REDACTOR,
    BackendError,
    BackendSession,
    LinkOptions,
    Mode,
    RedactingFilter,
    Reply,
    attachable,
)

SERVER_NAME = "coypu-builder-mcp"
INSTRUCTIONS = (
    "Access to a COYPU Builder backend's project: its alignments, runs and data sources. When the app is "
    "running, this session shares the project open in the app, read-only unless the server runs with "
    "--allow-writes. Otherwise it is a private session with no project: begin with project_open (a saved "
    ".coypub file) or project_new. Every tool wraps an experimental IPC method. Write tools exist only when "
    "the server runs with --allow-writes."
)
STOP_GRACE_S = 5.0  # a stop signal waits this long for the session to end before exiting
NO_APP_REFUSAL = (
    "no app is attached to this session, so there is no view to capture: start the COYPU Builder app, which "
    "shares its open project with this session"
)
RESOURCE_MIME = "application/json"
RESOURCE_CUT_MIME = "text/plain"  # a resource cut at the size limit is no longer JSON


@dataclass(frozen=True)
class ResourceSpec:
    uri: str
    name: str
    description: str
    method: str
    select: Callable[[dict[str, Any]], Any]


def _whole(result: dict[str, Any]) -> Any:
    return result


def _alignments(result: dict[str, Any]) -> Any:
    return result.get("alignments", [])


RESOURCES: tuple[ResourceSpec, ...] = (
    ResourceSpec(
        "coypu://project",
        "project",
        "The open project: name, path, CRS, base point, alignments and whether it has unsaved changes.",
        "project.get",
        _whole,
    ),
    ResourceSpec(
        "coypu://alignments",
        "alignments",
        "The alignments of the open project, from project.get.",
        "project.get",
        _alignments,
    ),
    ResourceSpec(
        "coypu://sources",
        "sources",
        "The data sources of the open project, from source.list.",
        "source.list",
        _whole,
    ),
)


def _resource_named(uri: str) -> ResourceSpec | None:
    return next((spec for spec in RESOURCES if spec.uri == uri), None)


def _refusal(text: str) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=REDACTOR.apply(text))], is_error=True
    )


async def call_tool(
    session: BackendSession, allow_writes: bool, name: str, arguments: Mapping[str, Any] | None
) -> types.CallToolResult:
    """One tool call. The first result after a change of backend session begins with the sentences that
    say so."""
    result = await _call_tool(session, allow_writes, name, arguments)
    notices = session.take_notices()
    return _with_notices(result, notices) if notices else result


def _with_notices(result: types.CallToolResult, notices: Sequence[str]) -> types.CallToolResult:
    body = "".join(block.text for block in result.content if block.type == "text")
    text = REDACTOR.apply("\n".join((*notices, body)))
    others = [block for block in result.content if block.type != "text"]  # an image stays as it is
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text), *others], is_error=result.is_error
    )


async def _joined(session: BackendSession) -> bool:
    """Whether the session shares the app's project. It connects first if it has not yet; when it cannot
    connect, the answer is no, so the private table is listed and the call reports the failure."""
    try:
        await session.link()
    except Exception:
        return False
    return session.joined


async def _app_refusal(session: BackendSession) -> types.CallToolResult | None:
    """The refusal of a tool that needs the app attached: the connection's own failure to connect, which keeps
    its message, or the lack of an app. None when the app is attached."""
    try:
        await session.link()
    except BackendError as exc:
        return _refusal(exc.message)
    except Exception as exc:
        return _refusal(f"the backend call failed unexpectedly ({type(exc).__name__})")
    return None if session.joined else _refusal(NO_APP_REFUSAL)


async def _call_tool(
    session: BackendSession, allow_writes: bool, name: str, arguments: Mapping[str, Any] | None
) -> types.CallToolResult:
    spec = tools.tool_named(name)
    if spec is None:
        return _refusal(f"unknown tool '{name}'")
    if spec.writes and not allow_writes:
        return _refusal(
            f"'{name}' writes the project or its files; start coypu-builder-mcp with --allow-writes to "
            "enable the write tools for this session"
        )
    if spec.tool in tools.JOINED_GATED and not allow_writes and await _joined(session):
        return _refusal(
            f"'{name}' would replace the project open in the app; start coypu-builder-mcp with "
            "--allow-writes "
            "to enable it for this session"
        )
    args = dict(arguments or {})
    if spec.tool == "project_open":
        args["read_only"] = (
            True  # an assistant's open takes no lock, so it never blocks the app (ADR 0014 §3)
        )
    gate = tools.gated_argument_refusal(spec.tool, args, allow_writes)
    if gate is not None:
        return _refusal(gate)
    problem = tools.argument_problem(tools.params_schema(spec.method), args)
    if problem is not None:
        return _refusal(problem)
    if spec.tool in tools.APP_TOOLS:
        refusal = await _app_refusal(session)
        if refusal is not None:
            return refusal
    try:
        reply = await session.request(spec.method, args)
    except BackendError as exc:
        return _refusal(exc.message)
    except Exception as exc:
        return _refusal(f"the backend call failed unexpectedly ({type(exc).__name__})")
    if spec.tool in tools.IMAGE_TOOLS:
        return _screenshot(reply)
    text = tools.render_result(reply.result, reply.blobs, spec.tool, redact=REDACTOR.apply)
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=False)


def _screenshot(reply: Reply) -> types.CallToolResult:
    """The PNG as image content, base64 with its mime type, beside its width and height as text. The image is
    not cut as text is: the backend has already limited it to 16 MiB, and the server checks that limit too."""
    png = reply.blob("png")
    if not png or len(png) > tools.IMAGE_LIMIT_BYTES:
        return _refusal("the app's capture is missing or larger than 16 MiB")
    size = {"width": reply.result.get("width"), "height": reply.result.get("height")}
    text = REDACTOR.apply(json.dumps(size, sort_keys=True, indent=2))
    image = types.ImageContent(
        type="image", data=base64.b64encode(png).decode("ascii"), mime_type=tools.IMAGE_MIME
    )
    return types.CallToolResult(content=[types.TextContent(type="text", text=text), image], is_error=False)


async def read_resource(session: BackendSession, uri: str) -> types.ReadResourceResult:
    spec = _resource_named(uri)
    if spec is None:
        raise MCPError(code=types.INVALID_PARAMS, message=f"unknown resource '{uri}'")
    try:
        reply = await session.request(spec.method, None)
    except BackendError as exc:
        raise MCPError(code=types.INTERNAL_ERROR, message=exc.message) from None
    payload = json.dumps(spec.select(reply.result), sort_keys=True, indent=2, ensure_ascii=False)
    full = REDACTOR.apply(payload)
    text = tools.cut_text(full, None)
    mime = RESOURCE_MIME if text == full else RESOURCE_CUT_MIME
    return types.ReadResourceResult(
        contents=[types.TextResourceContents(uri=spec.uri, mime_type=mime, text=text)]
    )


def build_server(*, allow_writes: bool, session: BackendSession) -> Server[BackendSession]:
    """The MCP server. `session` is the backend it talks to; the server's lifespan closes it on exit.
    Its join scope must match the flag: "full" with --allow-writes, else "read"."""
    scope = "full" if allow_writes else "read"
    if session.options.scope != scope:
        raise ValueError(f"the backend session's scope is '{session.options.scope}', not '{scope}'")

    @asynccontextmanager
    async def lifespan(_server: Server[BackendSession]) -> AsyncIterator[BackendSession]:
        try:
            yield session
        finally:
            await session.close()

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        joined = session.joined  # the mode known so far: listing never connects, or spawns a backend
        described = [tools.describe(spec, joined) for spec in tools.visible_tools(allow_writes, joined)]
        return types.ListToolsResult(tools=described)

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        return await call_tool(ctx.lifespan_context, allow_writes, params.name, params.arguments)

    async def on_list_resources(ctx: Any, params: Any) -> types.ListResourcesResult:
        resources = [
            types.Resource(
                uri=spec.uri, name=spec.name, description=spec.description, mime_type=RESOURCE_MIME
            )
            for spec in RESOURCES
        ]
        return types.ListResourcesResult(resources=resources)

    async def on_read_resource(ctx: Any, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        return await read_resource(ctx.lifespan_context, str(params.uri))

    return Server(
        SERVER_NAME,
        version=__version__,
        instructions=INSTRUCTIONS,
        lifespan=lifespan,
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
        on_list_resources=on_list_resources,
        on_read_resource=on_read_resource,
    )


_STOP_SIGNALS = tuple(name for name in ("SIGINT", "SIGTERM", "SIGBREAK") if hasattr(signal, name))


async def serve(allow_writes: bool, options: LinkOptions) -> None:
    """Serve one MCP session over stdio. The session ends when stdin closes or a stop signal arrives; either
    way the spawned backend, if any, is stopped first."""
    session = BackendSession(options)
    server = build_server(allow_writes=allow_writes, session=session)
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    previous = {
        getattr(signal, name): signal.signal(
            getattr(signal, name), lambda *_: loop.call_soon_threadsafe(stop.set)
        )
        for name in _STOP_SIGNALS
    }
    try:
        async with stdio_server() as (read_stream, write_stream):
            run = asyncio.ensure_future(
                server.run(read_stream, write_stream, server.create_initialization_options())
            )
            waiter = asyncio.ensure_future(stop.wait())
            await asyncio.wait({run, waiter}, return_when=asyncio.FIRST_COMPLETED)
            waiter.cancel()
            if run.done():
                run.result()
                return
            await session.close()
            run.cancel()
            await asyncio.wait({run}, timeout=STOP_GRACE_S)
            # The stdio reader is a thread blocked on stdin, which nothing can interrupt once the session has
            # ended. The spawned backend is stopped at this point, so the process ends here.
            sys.stdout.flush()
            sys.stderr.flush()
            os._exit(0)
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coypu-builder-mcp",
        description="MCP server for a COYPU Builder backend. Attaches to a running app, or spawns a backend.",
    )
    parser.add_argument(
        "--allow-writes",
        action="store_true",
        help="list and allow the write tools for this server process (one process per client session)",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--attach", action="store_true", help="attach to a running backend only")
    group.add_argument("--spawn", action="store_true", help="start a backend of this server's own")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _configure_logging() -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.WARNING)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    _configure_logging()
    mode = Mode.ATTACH if args.attach else Mode.SPAWN if args.spawn else Mode.AUTO
    if mode is Mode.ATTACH and not attachable():
        print(
            "coypu-builder-mcp: no running backend has a discovery record; start the app, or run without "
            "--attach",
            file=sys.stderr,
        )
        return 2
    scope = "full" if args.allow_writes else "read"
    anyio.run(serve, bool(args.allow_writes), LinkOptions(mode=mode, scope=scope))
    return 0


if __name__ == "__main__":
    sys.exit(main())
