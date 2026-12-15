"""A feature module for the lazy map's tests (T-208, Part C). Only a test puts it in the feature map,
so the production map never names it."""

from __future__ import annotations

from coypu_server import commands


@commands.command("probe.write", dict, lambda _request: "Probe write")
def execute_probe_write(session, project, request):
    raise AssertionError("the probe command is only registered, never run")


def handle_probe_read(session, params):
    return {"probe": "read"}, {}


def handle_probe_write(session, params):
    return {"probe": "write"}, {}
