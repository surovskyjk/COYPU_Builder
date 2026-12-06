"""Synthetic vector sources for the context-feature tests (T-150): GeoJSON text and GeoPackage files written
in the test itself. Nothing here is real data: coordinates are invented, and the GeoPackage follows the OGC
GeoPackage layout (`gpkg_contents`, `gpkg_geometry_columns`, `gpkg_spatial_ref_sys`, the `GP` header)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import shapely

GPKG_SPATIAL_REF = """
CREATE TABLE gpkg_spatial_ref_sys (
  srs_name TEXT NOT NULL, srs_id INTEGER PRIMARY KEY, organization TEXT NOT NULL,
  organization_coordsys_id INTEGER NOT NULL, definition TEXT NOT NULL, description TEXT)
"""
GPKG_CONTENTS = """
CREATE TABLE gpkg_contents (
  table_name TEXT NOT NULL PRIMARY KEY, data_type TEXT NOT NULL, identifier TEXT UNIQUE,
  description TEXT DEFAULT '', last_change DATETIME, min_x DOUBLE, min_y DOUBLE, max_x DOUBLE,
  max_y DOUBLE, srs_id INTEGER)
"""
GPKG_GEOMETRY_COLUMNS = """
CREATE TABLE gpkg_geometry_columns (
  table_name TEXT NOT NULL, column_name TEXT NOT NULL, geometry_type_name TEXT NOT NULL,
  srs_id INTEGER NOT NULL, z TINYINT NOT NULL, m TINYINT NOT NULL)
"""
SRS_ROWS = (
    ("WGS 84", 4326, "EPSG", 4326, 'GEOGCS["WGS 84"]', "geographic"),
    ("S-JTSK / Krovak East North", 5514, "EPSG", 5514, 'PROJCS["S-JTSK / Krovak East North"]', "projected"),
)


def geojson_text(document: Mapping[str, Any]) -> str:
    return json.dumps(document, ensure_ascii=False)


def write_geojson(path: Path, document: Mapping[str, Any] | str) -> Path:
    text = document if isinstance(document, str) else geojson_text(document)
    path.write_bytes(text.encode("utf-8"))
    return path


def quoted(name: str) -> str:
    """A table name as an SQL identifier, its double quotes doubled."""
    return '"' + name.replace('"', '""') + '"'


def gp_blob(geometry: shapely.Geometry, srs_id: int, *, empty: bool = False) -> bytes:
    """A GeoPackage geometry blob: the `GP` header with little-endian flags and no envelope, then the WKB."""
    flags = 0x01 | (0x10 if empty else 0)
    header = b"GP" + bytes([0, flags]) + int(srs_id).to_bytes(4, "little", signed=True)
    return header + shapely.to_wkb(geometry, output_dimension=2, byte_order=1)


def write_gpkg(
    path: Path,
    layers: Mapping[str, Sequence[tuple[Any, Mapping[str, Any]]]],
    *,
    srs_id: int = 4326,
    layer_srs: Mapping[str, int] | None = None,
) -> Path:
    """A GeoPackage with one feature table per entry of `layers`: `(geometry, attributes)` rows, geometries in
    the layer's SRS. `layer_srs` overrides the SRS of named layers."""
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(str(path))
    try:
        connection.execute(GPKG_SPATIAL_REF)
        connection.executemany("INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)", SRS_ROWS)
        connection.execute(GPKG_CONTENTS)
        connection.execute(GPKG_GEOMETRY_COLUMNS)
        for table, rows in layers.items():
            layer_id = (layer_srs or {}).get(table, srs_id)
            connection.execute(
                f"CREATE TABLE {quoted(table)} (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom BLOB, "
                "name TEXT, height REAL)"
            )
            connection.execute(
                "INSERT INTO gpkg_contents (table_name, data_type, identifier, srs_id) "
                "VALUES (?, 'features', ?, ?)",
                (table, table, layer_id),
            )
            connection.execute(
                "INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', 'GEOMETRY', ?, 0, 0)", (table, layer_id)
            )
            for geometry, attributes in rows:
                connection.execute(
                    f"INSERT INTO {quoted(table)} (geom, name, height) VALUES (?, ?, ?)",
                    (gp_blob(geometry, layer_id), attributes.get("name"), attributes.get("height")),
                )
        connection.commit()
    finally:
        connection.close()
    return path
