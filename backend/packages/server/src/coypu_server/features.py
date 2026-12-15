"""The lazy feature map (T-208, Part C): a method whose handler lives in a feature module that is imported on
its first call.

`handlers.DISPATCH` names the handlers that load with the server. A method listed here instead names its
handler by module and function, and `app._handler_of` imports that module on the method's first call. A
method is in `DISPATCH` or in this map, never both (`check_disjoint`), and every method of `messages.METHODS`
is in one of them. `commands.is_command` reads `command` from the entry, so a command is known before its
module is imported.

The map ships empty: the handlers of the features that exist are still in `handlers.py`. A Phase 4 feature
adds its entries here (docs/tasks/README.md, "Adding methods").
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class FeatureHandler:
    """Where a method's handler is: `function` in the module `module` (an importable dotted name).

    `command` is True for a command (ADR 0013): `commands.is_command` answers it without importing `module`.
    """

    module: str
    function: str
    command: bool = False


FEATURE_HANDLERS: dict[str, FeatureHandler] = {
    # T-222: the IFC export foundation (ADR 0024)
    "ifc.export": FeatureHandler("coypu_server.ifc_views", "handle_ifc_export"),
    "ifc.validate": FeatureHandler("coypu_server.ifc_views", "handle_ifc_validate"),
    "ifc.mapping": FeatureHandler("coypu_server.ifc_views", "handle_ifc_mapping"),
    "ifc.classes": FeatureHandler("coypu_server.ifc_views", "handle_ifc_classes"),
    "entity.set_ifc": FeatureHandler("coypu_server.ifc_commands", "handle_entity_set_ifc", command=True),
}


def check_disjoint(dispatch: Collection[str], feature_handlers: Mapping[str, FeatureHandler]) -> None:
    """Refuses a method in both `DISPATCH` and the feature map: one of the two would never answer it."""
    both = sorted(set(dispatch) & set(feature_handlers))
    if both:
        raise ValueError(f"these methods are both in DISPATCH and in the feature map: {both}")
