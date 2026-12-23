"""Values and their sources (T-266, ADR 0030): `rules.details` and `catalogue.bundled_packs`, two reads.

`rules.details` lists a rule pack's limits and outlines with their sources, for the Pack details dialog; the
pack is a built-in one or one of the project's, by its hash. `catalogue.bundled_packs` lists the catalogue
packs shipped in `coypu_design/packs/`, each a folder of the T-261 layout, by the absolute path that
`catalogue.inspect_pack` and `catalogue.import_pack` read.
"""

from __future__ import annotations

from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.rules import load_pack
from coypu_design.rules.details import entries, gauges
from coypu_kernel.messages import keyed
from coypu_params import DefinitionError
from coypu_protocol import messages_sources as wire
from coypu_protocol.spec import ErrorCode
from coypu_server import check_view, handlers
from coypu_server.gauge_commands import pack_text
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session
from coypu_server.sources_wire import source_dto

HandlerResult = tuple[dict[str, Any], dict[str, Any]]

PACKS_PACKAGE: Final = "coypu_design"
PACKS_FOLDER: Final = "packs"
RULES_FOLDER: Final = "rules"
SUFFIXES: Final = (".yaml", ".yml")


def details(project: ProjectState, digest: str) -> wire.RulesDetailsResult:
    held = pack_text(project, digest)
    pack = check_view.pack_by_hash(project, digest)
    if held is None or pack is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "gauge.unknown_pack", hash=digest))
    text, shipped = held
    source = check_view.PROJECT
    if shipped:
        example = check_view.builtin_by_hash(digest) is not None
        source = check_view.BUILTIN if example else check_view.BUNDLED
    return wire.RulesDetailsResult(
        hash=pack.hash,
        name=pack.name,
        description=pack.description,
        modes=pack.modes,
        source=source,
        limits=tuple(
            wire.PackLimitDTO(
                key=entry.key,
                name=entry.name,
                text=entry.text,
                value=entry.value,
                unit=entry.unit,
                v_max_kmh=entry.v_max_kmh,
                source=source_dto(entry.source),
                valid_from=entry.valid_from,
                category=entry.category,
            )
            for entry in entries(pack, text)
        ),
        gauges=tuple(
            wire.PackGaugeDTO(
                name=entry.name, points=entry.points, default=entry.default, source=source_dto(entry.source)
            )
            for entry in gauges(pack)
        ),
    )


def handle_rules_details(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.RulesDetailsParams)
    return msgspec.to_builtins(details(project, req.hash)), {}


def packs_root() -> Path:
    """The folder of the bundled catalogue packs, `coypu_design/packs/`."""
    return Path(str(resources.files(PACKS_PACKAGE) / PACKS_FOLDER))


def _of_readme(folder: Path) -> tuple[str, str]:
    """A pack's title and description from its `README.md`: the first heading and the paragraph under it
    (T-278, a pack without rule packs); the folder's name and none without them."""
    file = folder / "README.md"
    if not file.is_file():
        return folder.name, ""
    parts = [part.strip() for part in file.read_bytes().decode("utf-8").split("\n\n")]
    if len(parts) < 2 or not parts[0].startswith("# "):
        return folder.name, ""
    return parts[0][2:].strip(), " ".join(parts[1].split())


def _bundled(folder: Path) -> wire.BundledPackDTO:
    title, description = _of_readme(folder)
    rules = folder / RULES_FOLDER
    files = sorted(p for p in rules.iterdir() if p.suffix in SUFFIXES) if rules.is_dir() else []
    for file in files:
        try:
            pack = load_pack(file.read_bytes().decode("utf-8"), source=file.name)
        except (DefinitionError, UnicodeDecodeError):
            continue
        title, description = pack.name, pack.description
        break
    return wire.BundledPackDTO(name=folder.name, title=title, description=description, path=str(folder))


@lru_cache(maxsize=1)
def bundled_packs() -> tuple[wire.BundledPackDTO, ...]:
    """The bundled catalogue packs, by folder name."""
    root = packs_root()
    if not root.is_dir():
        return ()
    return tuple(_bundled(folder) for folder in sorted(root.iterdir()) if folder.is_dir())


def handle_catalogue_bundled_packs(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    handlers._require_hello(session)
    return msgspec.to_builtins(wire.CatalogueBundledPacksResult(packs=bundled_packs())), {}
