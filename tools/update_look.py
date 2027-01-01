"""Bring the look of the COYPU manual into the client (T-345): tokens, fonts, logo and icons.

    python tools/update_look.py <folder with a copy of the COYPU_UI repository>

The copies are never edited by hand. A new version of the manual is this command, a look at the pictures,
and a commit. The shared icons keep the names Builder's code knows, see `ICONS`; an icon that is not named
there is Builder's own.
"""

import argparse
import json
import re
from pathlib import Path

CLIENT = Path(__file__).resolve().parent.parent / "client" / "addons"
LOOK = CLIENT / "coypu_core" / "look"

COPIES = {
    "dist/coypu_tokens.gd": "coypu_tokens.gd",
    "fonts/IBMPlexSans-Regular.ttf": "fonts/IBMPlexSans-Regular.ttf",
    "fonts/IBMPlexSans-SemiBold.ttf": "fonts/IBMPlexSans-SemiBold.ttf",
    "fonts/IBMPlexSans-Italic.ttf": "fonts/IBMPlexSans-Italic.ttf",
    "fonts/OFL.txt": "fonts/OFL.txt",
    "logo/icon/builder.svg": "logo/builder.svg",
}

# Builder's icon, by the end of its path under client/addons, and the icon of the manual with that meaning.
ICONS = {
    "alignment_design": "alignment",
    "copy": "copy",
    "drawing_export": "export",
    "export_envelope": "export",
    "eye_closed": "hide",
    "eye_open": "show",
    "file_more": "more",
    "file_open": "open",
    "file_recent": "time",
    "file_run": "vehicle",
    "file_save": "save",
    "file_save_as": "save-as",
    "fold_closed": "right",
    "fold_open": "down",
    "import_model": "model",
    "import_sources": "import",
    "junction_turnout": "turnout",
    "junction_warning": "signs/warning",
    "finding_error": "signs/error",
    "level_crossing": "crossing",
    "library": "library",
    "measure": "measure",
    "pause": "pause",
    "play": "play",
    "radial_add": "add",
    "radial_delete": "delete",
    "radial_edit": "edit",
    "radial_frame": "fit",
    "radial_more": "more",
    "radial_platform": "platform",
    "radial_signal": "signal",
    "references": "link",
    "runs_compute": "calculate",
    "settings": "settings",
    "system_catenary": "catenary",
    "system_crossing": "crossing",
    "system_platform": "platform",
    "system_signals": "signal",
    "vr_enter": "vr",
}

# The signs of a state (T-354) stand beside the tokens under the manual's own names, for every addon.
SIGNS = ("accepted", "error", "ok", "outdated", "running", "warning")


def copy_drawing(source: Path, target: Path) -> None:
    """Copy one SVG, white: Godot does not know currentColor, and the theme colours a white icon."""
    target.parent.mkdir(parents=True, exist_ok=True)
    drawing = re.sub("currentColor", "#ffffff", source.read_text(encoding="utf-8"))
    target.write_text(drawing.rstrip() + "\n", encoding="utf-8", newline="\n")


def update(manual: Path) -> str:
    """Copy everything and return the version of the manual."""
    version = json.loads((manual / "tokens" / "coypu.tokens.json").read_text(encoding="utf-8"))
    for source, target in COPIES.items():
        data = (manual / source).read_bytes()
        if not target.endswith(".ttf"):
            data = data.replace(b"\r\n", b"\n")
        (LOOK / target).parent.mkdir(parents=True, exist_ok=True)
        (LOOK / target).write_bytes(data)
    for name, shared in ICONS.items():
        found = list(CLIENT.glob(f"*/assets/icons/{name}.svg"))
        if len(found) != 1:
            raise SystemExit(f"{name}.svg: expected one file, found {len(found)}")
        copy_drawing(manual / "icons" / f"{shared}.svg", found[0])
    for sign in SIGNS:
        copy_drawing(manual / "icons" / "signs" / f"{sign}.svg", LOOK / "signs" / f"{sign}.svg")
    return str(version.get("version") or version.get("$version") or "unknown")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("manual", type=Path)
    version = update(parser.parse_args().manual)
    print(f"copied the manual, version {version}; write it into client/addons/coypu_core/look/README.md")


if __name__ == "__main__":
    main()
