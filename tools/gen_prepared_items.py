"""Write the prepared values of the shipped items and assemblies (`coypu_design.placement.prepared`).

    uv run python ../tools/gen_prepared_items.py            # from backend/: writes the files
    uv run python ../tools/gen_prepared_items.py --check    # exit 1 when a file is out of date

Run it after any change to an item or an assembly in `placement/catalogue` or in a bundled pack.
`tests/test_prepared_items.py` runs the check.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from importlib import resources
from typing import Any

from coypu_design.placement import assembly, item, prepared


def values_of(folders: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The checked values of every definition in the folders, read from the YAML, by the hash of its text."""
    root = resources.files("coypu_design")
    found: dict[str, dict[str, Any]] = {}
    for folder in folders:
        for path in sorted((root / folder).iterdir(), key=lambda entry: entry.name):
            if path.name.endswith(".yaml"):
                text = path.read_bytes().decode("utf-8")
                definition = item.load_definition(text, source=path.name)
                registry = item if definition.schema.kind == item.KIND else assembly
                found[item.text_hash(text)] = registry.checked_data(definition)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare only, and fail on a difference")
    check = parser.parse_args(argv).check
    root = resources.files("coypu_design")
    stale = []
    for name, folders in prepared.FILES.items():
        text = prepared.text_of(values_of(folders)).encode("utf-8")
        target = root / name
        if target.is_file() and target.read_bytes() == text:
            continue
        stale.append(name)
        if not check:
            target.write_bytes(text)
            print(f"wrote {name}: {len(text) // 1024} KiB")
    if check and stale:
        print(f"out of date: {', '.join(stale)}; run tools/gen_prepared_items.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
