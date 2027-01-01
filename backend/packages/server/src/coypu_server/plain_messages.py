"""Keys for sentences the code still raises as plain English (T-315, ADR 0019).

Most of the readers, the parameter language and older handlers raise an error with its English and no key.
`recognised` finds such a sentence among the templates of this table and gives its key and its values, so that
the client can show it in its own language. The code that raises it stays as it is, and its English with it.

A new sentence does not belong here: it is raised by its key (`coypu_kernel.messages.keyed`). When a sentence
of this table gets its own key, its line goes. `tests/test_plain_messages.py` fails when a template no longer
matches a sentence of the code.
"""

from __future__ import annotations

import re
from functools import cache
from string import Formatter
from typing import Final

from coypu_kernel.messages import MessageTable

MESSAGES: Final[MessageTable] = {
    "history.no_undo": "there is nothing to undo",
    "history.no_redo": "there is nothing to redo",
    "history.not_by_command": (
        "'{label}' cannot be {verb}: it was not made by a command, and undoing it is not supported yet"
    ),
    "history.no_entry": "the history has no entry {seq}",
    "history.step_failed": "could not step the history: {reason}",
    "history.not_recorded": "could not record the change: {reason}",
    "history.working_copy": "could not write the working copy: {reason}",
    "project.no_working_copy": "the project has no working copy",
    "project.number_range": "a number is out of range",
    "project.unknown_alignment": "unknown alignment_id '{alignment_id}'",
    "project.unknown_design": "unknown design_id '{design_id}'",
    "project.unknown_object": "unknown object_id '{object_id}'",
    "project.unknown_design_object": "unknown design object '{object_id}'",
    "project.unknown_source": "unknown source_id '{source_id}'",
    "project.unknown_run": "unknown run_id '{run_id}'",
    "project.unknown_variant": "unknown variant_id '{variant_id}'",
    "project.unknown_stage": "unknown stage_id '{stage_id}'",
    "project.unknown_trainset": "unknown trainset_id '{trainset_id}'",
    "project.unknown_vehicle": "unknown vehicle_id '{vehicle_id}'",
    "project.nothing_to_change": "nothing to change: give at least one field",
    "project.design_of_other_variant": (
        "design '{design_id}' belongs to another variant: activate that variant to use it"
    ),
    "project.no_crs_import": "project has no CRS; import an alignment or open the project with a crs first",
    "project.no_crs_export": "the project has no CRS; set one before exporting",
    "project.no_crs_alignment": "the project has no CRS, so its alignment cannot be written",
    "save.not_saved_yet": "the project has not been saved yet; give a path",
    "save.suffix": "the project file must end in {suffix}, got '{name}'",
    "save.is_folder": "'{path}' is a folder; give a file name",
    "save.no_folder": "no such folder: {path}",
    "save.folder_missing": "the folder of '{path}' does not exist",
    "save.path_not_absolute": "path must be absolute, got '{path}'",
    "save.too_many_sources": "could not save: a project file holds at most {limit} sources",
    "save.folder_read_only": "could not save '{name}': this folder cannot be written",
    "save.open_elsewhere": "could not save '{name}': it is open for editing by {holder}",
    "save.lock_busy": "could not save '{name}': its lock is being written by another process",
    "save.lock_changes": "the project lock of '{name}' keeps changing hands; try again",
    "save.failed": "could not save '{name}': {reason}",
    "save.refused": "could not save: {reason}",
    "save.no_working_copy": "'{name}' has no working copy to save",
    "save.changed_in_store": (
        "'{name}' changed in the working store since it was imported, so it was not written"
    ),
    "save.held_name": "'{name}' cannot be held in a project file: {reason}",
    "save.held_suffix": "'{name}' cannot be held in a project file: rename it to end in one of {accepted}",
    "open.damaged_reports": "'{name}' is damaged: SQLite reports '{reason}'",
    "open.damaged_version": "'{name}' is damaged: its schema version is not valid",
    "open.newer": (
        "'{name}' was made by a newer COYPU Builder (schema {version}, this version reads up to {limit})"
    ),
    "open.damaged_unreadable": "'{name}' is damaged: SQLite could not read it",
    "open.damaged_table": "'{name}' is damaged: table '{table}' is missing",
    "open.cannot_open": "'{name}' cannot be opened: {reason}",
    "open.cannot_read": "could not read '{name}': {reason}",
    "open.no_reader": "'{name}' needs the reader '{reader}', which is not installed",
    "open.not_copied": "could not copy '{name}' into the project's working store: {reason}",
    "file.missing": "no such file: {path}",
    "file.not_found_quoted": "no such file: '{name}'",
    "file.cannot_read": "the file cannot be read: {reason}",
    "file.no_crs": "file carries no CRS; pass crs",
    "file.no_alignments": "file carries no <Alignment> elements",
    "file.archive_no_landxml": "archive carries no embedded assets/*.xml LandXML",
    "file.archive_no_alignments": "embedded LandXML carries no <Alignment> elements",
    "import.failed": "import failed: {kind}: {reason}",
    "import.could_not": "could not import '{name}': {reason}",
    "import.paths_empty": "'paths' must not be empty",
    "import.path_twice": "'paths' lists a path twice",
    "import.no_path": "no path given",
    "import.path_given_twice": "path '{path}' is given twice",
    "import.formats_differ": "the files are of different formats ({names}); import one format at a time",
    "import.reader_kind": "reader '{reader}' does not read {kind} sources",
    "import.crs_not_horizontal": "{what} must be a horizontal 2D CRS (projected or geographic)",
    "import.crs_not_understood": "{what} '{text}' is not a coordinate reference system pyproj understands",
    "import.no_transformation": "cannot transform from {source} to the project CRS: {reason}",
    "import.clip_empty": "the clip region is empty",
    "import.from_provider": "attribution and licence come from the provider",
    # the descriptions of the online sources, as `import.formats` lists them
    "source.about_dmr5g": (
        "Bare-ground height points from the Czech national laser scan, downloaded one map sheet at a time. "
        "Czech Republic only."
    ),
    "source.about_dmr4g": (
        "A 5 m grid of bare-ground heights, downloaded one map sheet at a time. Czech Republic only."
    ),
    "source.about_dmp1g": (
        "A surface model: buildings and vegetation included. It gives building and canopy heights, and "
        "bare-ground queries skip it. Czech Republic only."
    ),
    "source.about_copernicus": (
        "Free worldwide heights on a grid of about 30 m. They follow treetops and rooftops, not bare ground, "
        "so use them only where better ground data is missing."
    ),
    "source.about_photo_sheets": (
        "Aerial photos of the Czech Republic, downloaded one map sheet at a time for offline work. "
        "Large: check the size first."
    ),
    "source.about_photo_stream": (
        "Aerial photos of the Czech Republic, streamed tile by tile while you look at them. "
        "Nothing is downloaded in advance."
    ),
    "source.no_hidden_layers": "hidden_layers is for a base map, and this is not one",
    "source.no_layer": "'{name}' has no layer named '{layer}'",
    "source.text_length": "{field} must be {minimum} to {maximum} characters, got {count}",
    "source.text_visible": "{field} must hold at least one visible character",
    "source.text_control": (
        "{field} must not hold a control character, a line or paragraph separator, or a "
        "bidirectional control character"
    ),
    "source.no_override": "'{object_id}' is an object of a {kind} source, which takes no override",
    "source.only_buildings": "only a building has a height to override",
    "source.not_a_base_map": "'{source_id}' is not a base map",
    "source.file_missing": "'{name}' is not available: its file is missing",
    "source.too_many_overrides": (
        "the project holds {limit} context overrides, the most it keeps; clear one first"
    ),
    "station.order": "station_from must not exceed station_to",
    "station.below": "station_from must be below station_to, got {start} and {end}",
    "station.outside": "stations must lie in the alignment, from {start} to {end}",
    "station.none_in_range": "the range holds no station at this spacing",
    "station.not_finite": "every station must be a finite number",
    "station.spacing_least": "spacing_m must be at least {limit:g} m, got {spacing:g}",
    "design.no_pi": "PI {pi} does not exist",
    "design.no_vpi": "VPI {vpi} does not exist",
    "design.pi_insert_range": "a PI can be inserted at 1..{last}, not {pi}",
    "design.ends_not_deleted": "the start and end points cannot be deleted",
    "design.vpi_insert_range": "a VPI can be inserted at 1..{last}, not {vpi}",
    "design.vpi_ends_not_deleted": "the start and end VPIs cannot be deleted",
    "design.line_speed": "a line speed must be above 0 and at most {limit:g} km/h, got {value:g}",
    "design.lost_reference": "'{name}' has lost its reference",
    "design.csv_paths": "give pis_path, vpis_path or both",
    "design.csv_new_needs_pis": "a new design needs pis_path",
    "design.points_not_finite": "every point needs finite coordinates",
    "variant.last_one": "a project keeps at least one variant, so this one stays",
    "variant.preferred": "'{name}' is the preferred variant: make another variant preferred first",
    "variant.name_taken": "a variant named '{name}' already exists in this project",
    "stage.date": "{field} must be a date as YYYY-MM-DD, got '{value}'",
    "stage.end_before_start": "planned_end is before planned_start",
    "stage.reassign_self": "reassign_to must name another stage",
    "stage.holds_objects": "stage '{name}' holds {count} objects: give reassign_to, another stage or null",
    "object.none_given": "give at least one object",
    "object.twice": "an object is listed more than once",
    "object.is_context": "'{object_id}' is a context object: only design objects take this",
    "terrain.revision_old": "terrain revision {revision} is out of date; list the tiles again",
    "terrain.build_failed": "terrain build failed: {kind}: {reason}",
    "context.kind_unknown": "'{kind}' is not a context kind (buildings, vegetation, water or models)",
    "context.index_failed": "context index failed: {kind}: {reason}",
    "context.drape_failed": "context drape failed: {kind}: {reason}",
    "context.mesh_failed": "context mesh failed: {kind}: {reason}",
    "source.tile_too_dense": (
        "{name} would need {size} bytes, more than the limit of {limit} bytes (15 MiB); the source is too "
        "dense for one tile"
    ),
    "run.no_vehicle": (
        "no vehicle of the project can run: add a trainset, or import a COYPU archive with its vehicles"
    ),
    "run.no_speeds": "no speeds have been computed for alignment '{alignment_id}'; compute them first",
    "run.catalogue_vehicle": "the catalogue has no vehicle '{vehicle}'",
    "run.catalogue_vehicle_key": "unknown catalogue vehicle '{vehicle}'",
    "run.units": "units must be >= 1, got {count}",
    "run.one_vehicle": "at least one vehicle is needed to run the engines",
    "run.stop_fields": "a stop needs a station in km and a dwell time in seconds",
    "run.one_tier": "at least one speed tier is needed",
    "run.names_no_alignment": "the LandXML has no Alignment element, so there is no alignment to read",
    "run.landxml_empty": "the LandXML text is empty, so there is no alignment to read",
    "run.no_elements": (
        "the alignment has no Line, Spiral or Curve element, so the engines have no track to design"
    ),
    "run.span": (
        "the horizontal span is {span:g} km, more than the {limit:g} km the port accepts; COYPU's result "
        "for such an alignment is undefined"
    ),
    "run.no_radius": "{what} at station {station:g} m is missing, so the element has no radius",
    "run.stations_fall": (
        "the element starts fall from {start:g} m to {end:g} m, so the stations do not increase; COYPU's "
        "result for such an alignment is undefined"
    ),
    "region.wall_side": "a wall stands on side 1 (left) or -1 (right)",
    "region.no_section": "no section is assigned at station {station:g}",
    "region.order": "{label} must start before it ends",
    "region.outside": "{label} must lie on the alignment, from {start:g} to {end:g}",
    "region.overlap": "{label} overlaps the region before it: regions run in station order",
    "region.transition_negative": "the transition of {label} must be a length of at least 0",
    "region.transition_long": "the transition of {label} is longer than the region",
    "region.target_needed": "{label} needs the target '{role}' bound to an alignment",
    "region.target_not_alignment": "{label} binds '{role}' to '{bound}', which is not an alignment here",
    "region.transition_gap": "the transition of {label} needs a region that ends where it starts",
    "region.transition_targets": (
        "the transition of {label} needs the same target bindings as the region before it"
    ),
    "section.unit": "{what} of '{section}' is {found}, not {expected} (a unit error)",
    "section.one_daylight": (
        "only one of '{first}' and '{second}' has a daylight, so they cannot blend over a transition: "
        "insert a region of its own instead"
    ),
    "section.no_parameter": "'{section}' has no parameter '{name}' to override",
    "section.override_unit": (
        "the override of '{name}' is {found}, but the parameter is {expected} (a unit error)"
    ),
    "section.component_missing": (
        "component '{name}' exists in '{first}' but not in '{second}', so the two cannot blend over a "
        "transition: insert a region of its own instead"
    ),
    "section.component_differs": (
        "component '{name}' is built differently in '{first}' and '{second}', so they cannot blend over a "
        "transition: insert a region of its own instead"
    ),
    "section.daylights_differ": (
        "the daylights of '{first}' and '{second}' are built differently, so the two cannot blend over a "
        "transition: insert a region of its own instead"
    ),
    "section.override_unknown": "the override of '{name}' names '{other}', which is not a parameter",
    "section.override_wrong": "the override of '{name}': {reason}",
    "section.parameter_wrong": "parameter '{name}' of '{section}': {reason}",
    "section.built_in_read_only": "a built-in section is read-only: duplicate it to edit it",
    "section.not_held": "the project does not hold this section: duplicate it to edit it",
    "section.no_corridor": "no corridor is built for design '{design_id}': build it with corridor.build",
    "section.sweep_many": (
        "the sweep needs {count} sections; the limit is {limit}. Use a coarser spacing_m or a "
        "shorter station range"
    ),
    "profile.too_many": (
        "the profile needs {stations} stations and {samples} terrain samples; the limits are "
        "{station_limit} stations and {sample_limit} samples. Use a coarser spacing_m, a shorter station "
        "range or a coarser sample_spacing_m"
    ),
    "formula.condition_needed": "'{operator}' needs a condition, found a value",
    "formula.values_needed": "'{operator}' needs values, found a condition",
    "formula.no_value": "the expression has no value",
    "formula.not_condition": "the expression is a value, not a condition",
    "formula.function": "the function '{name}' is not allowed",
    "formula.character": "the character {char} is not allowed",
    "formula.not_table": "'{table}' is not a table",
    "formula.table_entry": "table '{table}' has no entry \"{entry}\"",
    "formula.angle_unit": "{name} needs an angle: write 30 deg or 0.52 rad, not a bare number",
    "formula.equality": "use '==' for equality",
    "formula.attribute": "attribute access is not allowed",
    "formula.empty": "the expression is empty",
    "formula.expected": "expected '{expected}', found {found}",
    "formula.too_deep": "the expression nests deeper than {limit} levels",
    "formula.too_long": "the expression has more than {limit} nodes",
    "formula.string_only_key": 'a string is allowed only as a table key, as in name["key"]',
    "formula.ratio": "a ratio is written 1:n",
    "formula.ratio_number": "a ratio is written 1:n, with n a plain number",
    "formula.ratio_positive": "n in a ratio 1:n must be positive and not too small",
    "formula.arguments": "'{name}' takes {expected} argument(s), found {count}",
    "formula.branches": "both branches of 'if' must be values, or both conditions",
    "formula.unknown_name": "unknown name '{name}'",
    "formula.table_read": "'{name}' is a table; read an entry as {again}[\"key\"]",
    "formula.compare_units": "a comparison needs equal dimensions, found {left} and {right}",
    "formula.branch_units": "the branches of 'if' need equal dimensions, found {left} and {right}",
    "formula.add_units": "addition needs equal dimensions, found {left} and {right}",
    "formula.units": "{operation} needs equal dimensions, found {left} and {right}",
    "formula.division": "division by zero",
    "formula.step": "the rounding step must be positive",
    "formula.clamp": "clamp needs its lower bound not above its upper bound",
    "formula.number_range": "the number is out of range",
    "formula.chained": "comparisons cannot be chained; join them with 'and'",
    "formula.percent": "'%' after a number marks a percentage; there is no modulus operator",
    "formula.exponent": "an exponent must be dimensionless, found {found}",
    "formula.whole_power": "a dimensioned quantity can only be raised to a whole power",
    "formula.root": "the square root of a negative quantity is not real",
    "formula.not_finite": "the result is not a finite number",
    "formula.unit": "unknown unit '{unit}'",
    "formula.convert": "cannot express {found} in '{unit}' of {expected}",
    "model.licence": "a model needs its licence",
    "model.attribution": "a model needs its attribution",
    "model.text_length": "a licence has at most {licence} characters and an attribution {attribution}",
    "model.path": "the model's path must be absolute",
    "model.no_mesh": "the import of '{name}' returned no mesh blob",
    "model.not_held": "the project holds no imported model '{model}'",
    "model.failed": "the import of '{name}' failed in its worker: {reason}",
    "rules.note_length": "a note holds at most {limit} characters, got {count}",
    "rules.too_many": "a project holds at most {limit} rule packs",
    "rules.wrong_mode": "the pack '{name}' covers {modes}, not '{mode}'",
    "app.read_only_changes": "this connection is read-only; '{name}' changes state",
    "app.capture_busy": "a capture is already running; ask again when it has finished",
    "app.no_answer": "the app did not answer",
    "read.json": "'{name}' is not valid JSON: {reason}",
    "read.xml": "'{name}' is not well-formed XML: {reason}",
    "read.too_large": "'{name}' is {size} bytes, more than the limit of {limit} bytes",
    "read.nested": "'{name}' is nested deeper than {limit} levels",
    "read.zip": "'{name}' is not a readable ZIP archive: {reason}",
    "read.image": "'{name}' is not a readable image: {reason}",
    "read.raster": "'{name}' is not a readable raster: {reason}",
    "read.las": "'{name}' is not a readable LAS/LAZ file: {reason}",
    "read.zip_none": "'{name}' holds no {suffix} file",
    "read.zip_many": (
        "'{name}' holds {count} {suffix} files ({names}); a ZIP must hold exactly one, so import the files "
        "as separate paths"
    ),
    "read.zip_encrypted": "'{name}' in '{archive}' is encrypted",
    "read.zip_damaged": "'{name}' in '{archive}' is damaged: {reason}",
    "read.no_surface": "'{name}' holds no <Surface> element",
    "read.surface_points": "surface '{surface}': duplicate point ids",
    "read.surface_number": "surface '{surface}': a <P> holds a value that is not a number",
    "read.no_features": "'{name}' has no features list",
    "read.not_geojson": "'{name}' is not a GeoJSON object",
    "read.not_geojson_kind": "'{name}' is not a GeoJSON FeatureCollection or Feature",
    "read.not_osm": "'{name}' is not an OpenStreetMap XML file: its root is not 'osm'",
    "read.not_cityjson": "'{name}' is not a CityJSON file",
    "read.cityjson_version": "'{name}' is CityJSON version {version}, and only versions 1.0 to 2.0 are read",
    "read.cityjson_empty": "'{name}' has no CityObjects",
    "read.gpkg": "'{name}' is not a readable GeoPackage: {reason}",
    "read.gpkg_no_layer": "'{name}' holds no feature layer",
    "read.gpkg_layer": "the file holds no feature layer named '{layer}'",
    "read.gpkg_slow": "'{name}' took longer than {seconds:g} s to read; the file may be crafted",
    "read.shp_multipatch": "'{name}' holds multipatch shapes, which are 3D solids and are not read",
    "read.shp_no_dbf": "'{name}' has no .dbf beside it, and a shapefile needs one for its attributes",
    "read.shp_many": "'{name}' has {count} records, more than the limit MAX_FEATURES = {limit}",
    "read.shp_bad": "'{name}' is not a readable shapefile: {reason}",
    "read.shp_encoding": (
        "the attribute text of '{name}' is neither UTF-8 nor {fallback}, and no .cpg names its encoding"
    ),
    "read.shp_cpg": "the attribute text of '{name}' is not valid in the encoding its .cpg names",
    "read.feature_vertices": (
        "a feature has {count} vertices, more than the limit MAX_FEATURE_VERTICES = {limit}"
    ),
    "read.source_vertices": "the source has {count} vertices, more than the limit MAX_VERTICES = {limit}",
    "raster.no_georeference": "the raster is not georeferenced",
    "raster.north_up": "only north-up rasters (no rotation, rows running south) can be imported",
    "raster.order": (
        "a raster is georeferenced by its own transform, which is east-north; coordinate_order 'NE' does "
        "not apply to it"
    ),
    "raster.krovak": (
        "a raster with positive Krovak coordinates (X south, Y west) cannot be read; give it as East-North "
        "(negative) EPSG:5514 values"
    ),
    "raster.too_large": (
        "the requested raster area holds {count} cells (limit {limit}); set a clip to import less"
    ),
    "raster.crs": "the raster cannot be transformed into the project CRS",
    "image.palette": "the image uses an indexed-colour palette; convert it to RGB",
    "image.bands": "the image has {count} bands; only 1 (grey), 3 (RGB) and 4 (RGBA) can be imported",
    "image.depth": "the image holds {kind} samples; only 8-bit (uint8) imagery can be imported",
    "image.too_large": (
        "the requested image area holds {count} pixels (limit {limit}); set a coarser display_resolution_m "
        "or a clip to import less"
    ),
    "image.no_georeference": "the image is not georeferenced",
    "image.north_up": "only north-up images (no rotation, rows running south) can be imported",
    "image.krovak": (
        "an image with positive Krovak coordinates (X south, Y west) cannot be read; give it as East-North "
        "(negative) EPSG:5514 values"
    ),
    "image.crs": "the image cannot be transformed into the project CRS",
    "survey.too_few": (
        "the survey '{name}' has {count} point(s) inside the import; a survey needs at least {limit} to "
        "make a surface"
    ),
    "survey.too_many": "the survey has more than {limit:,} points after the clip",
    "terrain.three_points": "a TIN needs at least 3 distinct points, got {count}",
    "terrain.too_sparse": (
        "no triangle is inside the clip with all edges within {limit:g} m; the points are too sparse"
    ),
    "terrain.collinear": "the points are collinear or otherwise cannot be triangulated",
    "service.no_sheet": "no ČÚZK sheet overlaps the clip region",
    "service.no_ortho_sheet": "no ČÚZK orthophoto sheet overlaps the clip region",
    "service.many_sheets": (
        "the clip selects {count} ČÚZK sheets, more than the {limit} one import reads; use a smaller clip"
    ),
    "service.many_ortho_sheets": (
        "the clip selects {count} ČÚZK orthophoto sheets, more than the {limit} one import "
        "reads; use a smaller clip"
    ),
    "service.cuzk": "ČÚZK download service: {reason}",
    "service.many_tiles": (
        "the clip touches {count} Copernicus tiles, more than the {limit} one import reads; use"
        " a smaller clip"
    ),
    "service.no_tile": "no Copernicus DEM tile covers the clip region (open water has none)",
    "service.copernicus": "Copernicus DEM: {reason}",
    "service.attempts": "{server}: HTTP {status} after {attempts} attempts; the fetch failed",
    "service.slow": "{what}: the response took longer than {seconds:g} s to read; refused",
    "service.not_json": "{server}: the response is not JSON",
    "service.http_feature": "{server}: HTTP {status} for a feature request",
    "service.http_query": "{server}: HTTP {status} for a query",
    "service.many_boxes": (
        "the clip needs {count} boxes of {edge:g} m, more than the limit of {limit} requests a "
        "fetch; use a smaller clip"
    ),
    "service.wmts_crs": (
        "the ČÚZK orthophoto is in {crs}; this project is in {project_crs}, so create the project in {again}"
    ),
    "landxml.no_start": "element {index} ({kind}) has no Start point",
    "landxml.no_end": "Line {index} has no End point",
    "landxml.curve_points": "Curve {index} needs Center and End points",
    "landxml.spiral_length": "Spiral {index} has no length",
    "landxml.spiral_heading": (
        "Spiral {index} has neither a PI nor a continuous predecessor to take its heading from"
    ),
    "landxml.name_control": (
        "{where} has a control character (tab, newline or another code below 0x20), which LandXML cannot "
        "carry unchanged; rename it"
    ),
    "archive.not_coypu": "not a COYPU project file",
    "archive.vehicle": (
        "vehicle {index} ({name}): archive settings has trainParam but no trainMaxSpeed/trainBrakeDecel"
    ),
    "vehicle.no_data": "vehicle {name} has no traction, resistance or mass data to run",
    "vehicle.no_speed": "{path}: vehicle CSV has no Meta 'maxSpeedKmh' row",
    "vehicle.no_brake": "{path}: vehicle CSV has no Meta 'brakeDecelMs2' row",
    "vehicle.no_mass": "{path}: vehicle CSV supplies no mass (neither Meta 'massTonnes' nor Param)",
    "csv.empty": "{path}: kinematics CSV is empty",
    "csv.no_rows": "{path}: kinematics CSV has a header but no data rows",
    "csv.no_time": "{path}: kinematics CSV has no time data; cannot normalise without a time axis",
}

INNER_FIELDS: Final = ("reason",)
"""The fields that can hold a sentence of their own: its key goes in `keyed`, its values beside the outer."""


@cache
def _patterns() -> tuple[tuple[str, re.Pattern[str], dict[str, str]], ...]:
    """(key, the pattern of its English, the number format of each field), the most literal template first."""
    found = []
    for key, template in MESSAGES.items():
        pattern, literal, formats = "", 0, {}
        for text, name, spec, _conversion in Formatter().parse(template):
            pattern += re.escape(text)
            literal += len(text)
            if name is not None:
                formats[name] = spec or ""
                pattern += f"(?P<{name}>.*?)"
        found.append((literal, key, re.compile(pattern, re.DOTALL), formats))
    found.sort(key=lambda entry: (-entry[0], entry[1]))
    return tuple((key, pattern, formats) for _literal, key, pattern, formats in found)


def recognised(message: str) -> tuple[str, dict[str, str | int | float]]:
    """The key of `message` and its named values; ("", {}) for a sentence this table does not know."""
    for key, pattern, formats in _patterns():
        match = pattern.fullmatch(message)
        if match is None:
            continue
        args: dict[str, str | int | float] = {}
        for name, text in match.groupdict().items():
            args[name] = _value(text, formats[name])
            if name in INNER_FIELDS:
                inner, values = recognised(text)
                if inner:
                    args = {**values, **args, "keyed": inner}
        return key, args
    return "", {}


def whole_key(sentence: str, table: MessageTable) -> str:
    """The key of a sentence without values, in `table` or in this module's; "" when neither holds it."""
    return next((key for held in (table, MESSAGES) for key, text in held.items() if text == sentence), "")


def _value(text: str, spec: str) -> str | int | float:
    """The value a field was written from: a whole number, a number of a number format, or the text itself."""
    if re.fullmatch(r"-?\d{1,15}", text):
        return int(text)
    if spec:
        try:
            return float(text.replace(",", ""))
        except ValueError:
            return text
    return text
