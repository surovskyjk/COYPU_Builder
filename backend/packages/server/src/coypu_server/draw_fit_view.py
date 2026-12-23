"""`design.fit_points` (T-299): what a drawing makes before it is a design. A read."""

from __future__ import annotations

import math
from typing import Any

import msgspec

from coypu_design.alignment import draw_fit
from coypu_kernel.messages import keyed
from coypu_protocol import messages_draw as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import design_start, handlers
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import Session

MAX_POINTS = 500


def handle_design_fit_points(
    session: Session, params: dict[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.DesignFitPointsParams)
    if len(req.points) > MAX_POINTS or not all(math.isfinite(v) for point in req.points for v in point):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "design.draw_points", limit=MAX_POINTS))
    defaults = design_start.curve_defaults(design_start.template_for(project, req.template))
    fit = draw_fit.fit_points(req.points, defaults)
    reply = wire.DesignFitPointsResult(
        radius_m=None if defaults is None else defaults.radius_m,
        length_m=fit.length_m,
        feasible=fit.feasible,
        pis=tuple(wire.PiFitDTO(pi.index, pi.radius_m, pi.fits_m, pi.ok) for pi in fit.pis),
    )
    return msgspec.to_builtins(reply), {}
