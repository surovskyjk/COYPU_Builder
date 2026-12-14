"""The keyed sentences of io-gis (ADR 0019, T-184).

Each key is a stable dotted name, its template holds the English of the sentence, and its `{name}`
fields are the named arguments. Rewording a template keeps its key; a key is never reused for another
meaning. The sentence of a key is byte-identical to the one the code produced before it was keyed.

The keys cover `envelope.py`, the corridor envelope export (the T-184 slice). Other io-gis sentences
are not keyed yet.
"""

from __future__ import annotations

from typing import Final

MESSAGES: Final[dict[str, str]] = {
    "import.no_crs": (
        "the source declares no coordinate reference system; choose one in the import settings, "
        "it will not be guessed"
    ),
    "import.no_crs_files": (
        "the source declares no coordinate reference system; choose one in the import settings, "
        "it will not be guessed [{files}]"
    ),
    "import.crs_differs": (
        "the files declare different coordinate reference systems ({listing}); none is assumed"
    ),
    "osm.bad_gateway": (
        "HTTP {status} from the Overpass server: try later, or choose another server in Settings."
    ),
    "gis.extra_missing": (
        "the '{module}' package is not installed; install the optional GIS dependencies "
        "with `uv sync --extra gis`"
    ),
    "envelope.unknown_crs": "unknown output CRS EPSG:{epsg}: {reason}",
    "envelope.crs_not_horizontal": "EPSG:{epsg} is not a horizontal 2D CRS (projected or geographic)",
    "envelope.refuse_overwrite": (
        "refusing to overwrite existing file(s): {names}; set overwrite (CLI: --force) to replace"
    ),
    "envelope.buffer_range": "buffer_m must be > 0 and at most {max_m:g} m, got {buffer_m}",
    "envelope.cap": "cap must be 'round' or 'flat', got '{cap}'",
    "envelope.simplify_negative": "simplify_m must be >= 0, got {simplify_m}",
    "envelope.densify_not_positive": "densify_m must be > 0, got {densify_m}",
    "envelope.no_alignment": "at least one alignment is required",
    "envelope.range_needs_one": "a station range is only valid with exactly one alignment",
    "envelope.corridor_geometry": "cannot build the corridor geometry: {reason}",
    "envelope.unsupported_format": "unsupported envelope format '{suffix}'; use .geojson, .json or .shp",
    "envelope.empty": "the envelope geometry is empty",
    "envelope.no_epsg": "the project CRS has no EPSG code; pass an output epsg",
    "envelope.build_failed": "cannot build the envelope in EPSG:{epsg}: {reason}",
    "envelope.prj_not_writable": "EPSG:{epsg} cannot be written as an ESRI .prj: {reason}",
    "envelope.non_finite": "reprojection produced non-finite coordinates; the envelope lies outside the CRS",
}
