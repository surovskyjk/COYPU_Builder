"""A gauge written into a rule pack's text (T-264 contract 3): `with_gauge` adds a named outline to the pack's
`gauges`, and can make it the pack's `gauge.default` and rename the pack, keeping the rest of the text, its
comments and its order as the definition language writes them back (ADR 0016).

The outline is written as one flow sequence of `[y, z]` pairs. The new text is loaded again before it is given
back, so a pack the edit would break is refused here, with the loader's line and column. Pure: text in, text
out.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_design.rules.pack import RulePack, load_pack
from coypu_design.rules.schema import GAUGE_DEFAULT, GAUGE_NAME_PATTERN, MAX_GAUGES
from coypu_kernel.messages import keyed
from coypu_params import DefinitionError, load
from coypu_params.loader import dump

PLACEHOLDER: Final = "coypu_gauge_placeholder_t264"
NAME: Final = re.compile(GAUGE_NAME_PATTERN)
MAX_NAME_CHARS: Final = 80


def _number(value: float) -> str:
    text = repr(float(value))
    return text[:-2] if text.endswith(".0") else text


def flow(points: Sequence[tuple[float, float]]) -> str:
    """The outline as a flow sequence: `[[-1.5, 0.1], [1.5, 0.1], ...]`."""
    return "[" + ", ".join(f"[{_number(y)}, {_number(z)}]" for y, z in points) + "]"


def copy_name(name: str) -> str:
    """The name of a project's copy of a built-in pack."""
    suffix = " (project copy)"
    return name[: MAX_NAME_CHARS - len(suffix)] + suffix


def with_gauge(
    text: str,
    pack: RulePack,
    name: str,
    points: Sequence[tuple[float, float]],
    *,
    default: bool = False,
    rename: str | None = None,
    source: str = "rules",
) -> tuple[str, RulePack]:
    """The text of `pack` (whose text is `text`) with the gauge `name` added, and the pack it loads as. With
    `default`, the pack's common `gauge.default` names the new gauge; with `rename`, the pack takes that
    name. Refused: a name that is not a gauge name (`gauge.bad_name`), one the pack holds already
    (`gauge.name_taken`), a pack that holds `MAX_GAUGES` (`gauge.pack_full`), or a text that does not load
    again (`gauge.pack_edit`), each a `MessageError`."""
    if not NAME.match(name):
        raise keyed(MESSAGES, "gauge.bad_name", name=name)
    if name in pack.gauges:
        raise keyed(MESSAGES, "gauge.name_taken", pack=pack.name, name=name)
    if len(pack.gauges) >= MAX_GAUGES:
        raise keyed(MESSAGES, "gauge.pack_full", pack=pack.name, limit=MAX_GAUGES)
    try:
        definition = load(text, source=source)
        holder = definition.data
        if isinstance(holder.get("gauges"), dict):
            definition.set(("gauges", name), PLACEHOLDER)
            outline = flow(points)
        else:
            definition.set(("gauges",), PLACEHOLDER)
            outline = "{" + name + ": " + flow(points) + "}"
        filler: dict[str, str] = {PLACEHOLDER: outline}
        if default:
            if isinstance(holder.get("common"), dict):
                definition.set(("common", GAUGE_DEFAULT), name)
            else:
                second = PLACEHOLDER + "_common"
                definition.set(("common",), second)
                filler[second] = "{" + GAUGE_DEFAULT + ": " + name + "}"
        if rename is not None:
            definition.set(("name",), rename)
        written = dump(definition)
        for token in sorted(filler, key=len, reverse=True):
            if written.count(token) != 1:
                raise keyed(MESSAGES, "gauge.pack_edit", reason=f"{token} is not once in the text")
            written = written.replace(token, filler[token])
        return written, load_pack(written, source=source)
    except DefinitionError as error:
        raise keyed(MESSAGES, "gauge.pack_edit", reason=str(error)) from None
