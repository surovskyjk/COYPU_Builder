"""The params a method's seeded ids are keyed by (ADR 0028 §3, T-231 B).

A method's ids are keyed by its params as the history keeps them, so that the same command gives the same ids
in the app and in a build of its exported recipe:

- an import or a source removal keeps no local path and no provider query in the journal (`_journal_params`),
  and a recipe names its files beside itself, at other paths than the app read them from;
- no method keys its ids by `job_id`, which names the client's request, not the change.

`app._dispatch` keys every method's scope by `scope_params`, and the recipe runner and `history.export_recipe`
compute the same key from it.
"""

from __future__ import annotations

from typing import Any, Final

from coypu_server.commands import RECORDED_METHODS
from coypu_server.handlers import _UNJOURNALLED_PARAMS

REQUEST_PARAMS: Final = frozenset({"job_id"})
"""The params that name a request and are never part of a key."""


def scope_params(method: str, params: dict[str, Any] | None) -> dict[str, Any]:
    """The params `method`'s ids are keyed by: `params` without the ones the history does not keep."""
    dropped = _UNJOURNALLED_PARAMS if method in RECORDED_METHODS else REQUEST_PARAMS
    return {key: value for key, value in (params or {}).items() if key not in dropped}
