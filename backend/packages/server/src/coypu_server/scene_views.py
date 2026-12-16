"""The scene's read: `scene.sun` (T-234, ADR 0025 §2). It changes nothing: no history entry and no revision.

The sun is the backend's (ADR 0001): the place is the base point through the project CRS, the time is the
request's `utc` or else the project setting `sun.utc` (its default from the project's longitude), and the
angles come from `coypu_kernel.sun`. The azimuth is turned onto the grid by the CRS's meridian convergence at
the base point.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import msgspec

from coypu_document import settings as project_settings
from coypu_kernel import sun
from coypu_kernel.crs import grid_convergence_deg
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol import messages_scene as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import handlers
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import Session

HandlerResult = tuple[dict[str, Any], dict[str, Any]]


def _parse_time(text: str) -> datetime:
    """The UTC moment `text` names. A time with no zone is refused with `scene.sun.naive_time`."""
    try:
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "scene.sun.bad_time", time=text)) from exc
    if moment.utcoffset() is None:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "scene.sun.naive_time", time=text))
    return moment.astimezone(sun.UTC)


def _utc_text(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def handle_scene_sun(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.SceneSunParams)
    if project.crs is None or project.base_point is None:
        raise refusal(ErrorCode.CRS_REQUIRED, keyed(MESSAGES, "scene.sun.no_location"))
    base = project.base_point
    lon_arr, lat_arr = project.crs.to_wgs84(base.easting, base.northing)
    lon_deg, lat_deg = float(lon_arr), float(lat_arr)
    if req.utc is not None:
        moment = _parse_time(req.utc)
    else:
        text = project.settings.get(project_settings.SUN_UTC)
        moment = (
            _parse_time(project_settings.value_of(text)) if text is not None else sun.default_utc(lon_deg)
        )
    try:
        position = sun.position(lat_deg, lon_deg, moment)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    convergence = grid_convergence_deg(project.crs, base.easting, base.northing)
    grid_azimuth = (position.azimuth_deg - convergence) % 360.0
    direction = sun.godot_direction(grid_azimuth, position.elevation_deg)
    result = wire.SceneSunResult(
        utc=_utc_text(moment),
        lat_deg=lat_deg,
        lon_deg=lon_deg,
        azimuth_deg=position.azimuth_deg,
        elevation_deg=position.elevation_deg,
        grid_azimuth_deg=grid_azimuth,
        direction=direction,
        below_horizon=position.elevation_deg < 0.0,
    )
    return msgspec.to_builtins(result), {}
