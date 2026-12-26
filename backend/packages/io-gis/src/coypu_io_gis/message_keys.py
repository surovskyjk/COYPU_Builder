"""The keyed sentences of io-gis (ADR 0019, T-184).

Each key is a stable dotted name, its template holds the English of the sentence, and its `{name}`
fields are the named arguments. Rewording a template keeps its key; a key is never reused for another
meaning. The sentence of a key is byte-identical to the one the code produced before it was keyed.

The keys cover `envelope.py`, the corridor envelope export (the T-184 slice), and every warning a built-in
importer returns (T-250, F214), each rendered through `coypu_io_gis.sources.warned`. Other io-gis sentences
are not keyed yet.
"""

from __future__ import annotations

from typing import Final

from coypu_kernel.extras import SYNC_COMMAND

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
        f"with `{SYNC_COMMAND}`"
    ),
    "envelope.unknown_crs": "unknown output CRS EPSG:{epsg}: {reason}",
    "envelope.crs_not_horizontal": "EPSG:{epsg} is not a horizontal 2D CRS (projected or geographic)",
    "envelope.refuse_overwrite": (
        "refusing to overwrite existing file(s): {names}; set overwrite (CLI: --force) to replace"
    ),
    "envelope.buffer_range": "the buffer must be above 0 m and at most {max_m:g} m, got {buffer_m}",
    "envelope.cap": "cap must be 'round' or 'flat', got '{cap}'",
    "envelope.simplify_negative": "the simplification tolerance must be 0 m or more, got {simplify_m}",
    "envelope.densify_not_positive": (
        "the greatest distance between points must be above 0 m, got {densify_m}"
    ),
    "envelope.no_alignment": "at least one alignment is required",
    "envelope.range_needs_one": "a station range is only valid with exactly one alignment",
    "envelope.corridor_geometry": "cannot build the corridor geometry: {reason}",
    "envelope.unsupported_format": "unsupported envelope format '{suffix}'; use .geojson, .json or .shp",
    "envelope.empty": "the envelope geometry is empty",
    "envelope.no_epsg": "the project CRS has no EPSG code; pass an output epsg",
    "envelope.build_failed": "cannot build the envelope in EPSG:{epsg}: {reason}",
    "envelope.prj_not_writable": "EPSG:{epsg} cannot be written as an ESRI .prj: {reason}",
    "envelope.non_finite": "reprojection produced non-finite coordinates; the envelope lies outside the CRS",
    # T-250: the importers' warnings (F214), each byte-identical to the sentence it replaced
    "import.compound_crs": (
        "{what} is a compound CRS; its vertical part is recorded but heights are not transformed"
    ),
    "import.declared_crs_unparsed": "the declared CRS '{declared}' could not be parsed",
    "import.crs_overridden": "the chosen CRS '{chosen}' overrides the CRS the source declares ('{declared}')",
    "import.not_of_kind": (
        "{count} feature(s) do not belong to {kind} under the rules of the file and were skipped"
    ),
    "import.no_objects": (
        "the import produced no objects: every file was empty after the class filter, nodata handling "
        "and clip (see the warnings above)"
    ),
    "import.too_large_to_save": "{limit}, so the project cannot be saved with it",
    "import.reading_not_kept": (
        "the reading of '{name}' is not kept in the project file, so it is read again on each open: {reason}"
    ),
    "provider.sheets_to_download": "{sheets} sheet(s), {mb:.1f} MB to download",
    "provider.over_max_total": (
        "the selection is {mb:.1f} MB, over the limit of {limit:g} MB: the import will be refused unless "
        "the limit is raised"
    ),
    "provider.no_sheet": "no sheet overlaps the clip region",
    "cuzk.dmr5g_note": (
        "DMR 5G is a point cloud of ground key points, all of LAS class 8: keep every class (no filter is "
        "suggested). Heights are Bpv (EPSG:5705) and are not transformed"
    ),
    "cuzk.dmp1g_note": (
        "DMP 1G is a point cloud of the surface, buildings and vegetation included, as LAS. Heights are Bpv "
        "(EPSG:5705) and are not transformed"
    ),
    "cuzk.dmr4g_note": (
        "DMR 4G is a 5 m height grid of the ground. Heights are Bpv (EPSG:5705) and are not transformed"
    ),
    "cuzk.ortho_note": (
        "the orthophoto sheets are JPEG with world files and carry no CRS: they are in EPSG:5514"
    ),
    "cuzk.no_ortho_sheet": "no orthophoto sheet overlaps the clip region",
    "cuzk.ortho_editions": "orthophoto editions: {editions}",
    "wmts.streamed": (
        "streamed: nothing is downloaded at import; the tiles are fetched while the view shows them, "
        "from {matrices} tile matrices (finest pixel {pixel:.3f} m)"
    ),
    "wmts.capabilities_read": (
        "{layer}: TileMatrixSet {matrix_set}, {matrices} matrices; only the capabilities document was read"
    ),
    "wmts.descriptor_streamed": (
        "streamed: the descriptor holds no tiles; they are fetched while the view shows them"
    ),
    # T-259: the streamed imagery client (`imagery/service_client.py`), shared by the WMTS and WMS layers
    "imagery.too_many_redirects": "{label}: {url}: more than {count} redirects",
    "imagery.http_status": "{label}: {url}: HTTP {status}",
    "imagery.length_over": "the tile's Content-Length {declared} is over the {limit} bytes allowed",
    "imagery.body_over": "the body is over the {limit} bytes allowed",
    # T-259: the WMS overlay (`imagery/wms.py`) and the cadastral map
    "imagery.overlay_out_of_scale": ("{label} is drawn only at 1:{scale} and larger; zoom in to see it"),
    "wms.refused_url": "WMS: refused URL '{url}' ({reason})",
    "wms.capabilities_unreadable": "the WMS capabilities are not safe, readable XML: {reason}",
    "wms.capabilities_number": "unreadable capabilities number '{text}'",
    "wms.capabilities_empty": "{label}: the capabilities request answered without a body",
    "wms.not_capabilities": "the document is not a WMS 1.3.0 capabilities document",
    "wms.no_getmap": "the WMS capabilities name no GetMap address",
    "wms.no_png": "{label}: the service offers no PNG images, so it cannot be drawn over other imagery",
    "wms.layer_missing": "the WMS capabilities name no layer '{layer}'",
    "wms.layer_crs": "the WMS layer '{layer}' is not offered in {crs}",
    "wms.layer_unknown": "the service offers no layer '{layer}'; it offers {offered}",
    "wms.no_layer": "{label}: choose at least one layer to draw",
    "wms.clip_outside": "{label}: the import clip does not overlap the clip in its descriptor",
    "wms.descriptor_unreadable": "'{name}' is not a WMS descriptor",
    "wms.descriptor_version": (
        "'{name}' is a WMS descriptor with fields or a version this build does not read"
    ),
    "wms.descriptor_field": "the WMS descriptor's {field} is not usable",
    "wms.project_crs": (
        "the {label} is in {crs}; this project is in {project}, so create the project in {crs}"
    ),
    "wms.streamed": (
        "streamed: nothing is downloaded at import; {label} is fetched while the view shows it, "
        "at scales of 1:{scale} and larger"
    ),
    "wms.overlay": (
        "{label} is drawn over the other imagery at {opacity} % opacity; the Layers panel changes it"
    ),
    "wms.capabilities_read": "{label}: {layers} layers offered; only the capabilities document was read",
    "wms.descriptor_streamed": "streamed: {label} is fetched while the view shows it",
    "wms.request_failed": "{label}: a part of the overlay was not loaded ({reason}); it is left out there",
    # T-259: the INSPIRE cadastral parcels (`providers/cuzk_parcels.py`)
    "parcels.description": (
        "Cadastral parcels of the Czech Republic: their boundaries and numbers, as base-map lines and texts "
        "draped on the terrain, and the parcels the corridor crosses in the checks report."
    ),
    "parcels.windows": (
        "the clip is asked in {windows} windows of at most {edge:g} m a side; at most {limit} parcels are "
        "kept"
    ),
    "parcels.fetched": "{parcels} parcels in {windows} windows; a parcel in two windows is kept once",
    "parcels.too_many": (
        "{server}: the clip holds more than {limit} parcels, and a parcel list is never cut; import a "
        "narrower clip"
    ),
    "parcels.too_many_windows": (
        "the clip needs {windows} windows of {edge:g} m, more than the limit of {limit} requests a fetch; "
        "use a smaller clip"
    ),
    "parcels.too_many_vertices": "the parcels have more than {limit} vertices; import a narrower clip",
    "parcels.answer_too_large": "a parcels answer is over the {limit} bytes allowed",
    "parcels.answer_unreadable": "a parcels answer {reason}",
    "parcels.not_features": "a parcels answer is not a feature collection",
    "parcels.answer_crs": "a parcels answer names {crs}; the provider reads {expected}",
    "parcels.file_unreadable": "'{name}' is not a parcels file",
    "parcels.file_version": "'{name}' is a parcels file of a version this build does not read",
    "wms.cadastre_description": (
        "The Czech cadastral map: parcel boundaries, parcel numbers and buildings, drawn over the other "
        "imagery while you look at them. Nothing is downloaded in advance."
    ),
    "image.not_georeferenced": (
        "the image is not georeferenced (no GeoTIFF tags and no world file beside it); it cannot be imported"
    ),
    "image.rotated": "the image is rotated or not north-up; only north-up images can be imported",
    "image.world_file_no_crs": "the world file declares no coordinate reference system",
    "image.outside_clip": "{name}: the image does not overlap the clip region",
    "image.no_valid_pixels": (
        "{name}: no valid pixels inside the clip region (all nodata, transparent or outside the clip)"
    ),
    "raster.resolution": "resolution: cell size {x:g} x {y:g} (source units)",
    "raster.not_georeferenced": "the raster is not georeferenced; it cannot be imported",
    "raster.rotated": "the raster is rotated or not north-up; only north-up rasters can be imported",
    "raster.bands": "the raster has {bands} bands; band 1 is read as the height",
    "raster.outside_clip": "{name}: the raster does not overlap the clip region",
    "raster.no_valid_heights": (
        "{name}: no valid heights inside the clip region (all nodata or outside the clip polygon)"
    ),
    "copernicus.tiles": (
        "{tiles} tile(s) of 1 degree; only the window covering the clip is read from each "
        "({cached} already in the cache)"
    ),
    "copernicus.surface": (
        "Copernicus GLO-30 is a digital surface model: it includes tree canopy and buildings, so it lies "
        "metres "
        "above bare ground where those stand; it is only a generic landscape, not ground"
    ),
    "copernicus.datum": (
        "heights refer to EGM2008 (EPSG:3855) and are not transformed to the project's vertical datum "
        "(Phase 1): expect a constant offset from ground heights such as ČÚZK's Bpv"
    ),
    "copernicus.no_tile_http": (
        "{name}: no such tile (HTTP {status}); open water has none, or the service refused it; skipped"
    ),
    "copernicus.no_tile_outside": (
        "{name}: no such tile (outside the raster); open water has none, or the service refused it; skipped"
    ),
    "vector.file_no_crs": "the file declares no coordinate reference system; none is assumed",
    "vector.file_several_crs": "the file names more than one coordinate reference system; none is assumed",
    "vector.file_not_epsg": "the file names '{name}', which is not an EPSG code; none is assumed",
    "vector.features_skipped": "{count} feature(s) skipped: a feature {reason}",
    "vector.no_feature": "no feature of the file can be read",
    "geojson.crs_member_empty": "the crs member names no coordinate reference system; none is assumed",
    "geojson.crs_member_not_epsg": (
        "the crs member names '{name}', which is not an EPSG code; none is assumed"
    ),
    "geojson.rings_not_closed": "{count} polygon ring(s) are not closed in the file; they are read as closed",
    "geojson.attributes_dropped": (
        "{count} attribute value(s) dropped: nested or non-finite values, names over 64 characters, or "
        "attributes past the first 32 of a feature"
    ),
    "vector.file_declares_not_epsg": "the file declares '{name}', which is not an EPSG code; none is assumed",
    "cityjson.objects_skipped": "{count} CityObject(s) of '{name}' skipped: a building {reason}",
    "cityjson.convex_footprints": (
        "{count} building(s) of '{name}' have neither LOD0 nor GroundSurface geometry; their footprint is "
        "the convex outline of their lowest vertices"
    ),
    "cityjson.degenerate_polygons": "{count} polygon(s) of '{name}' with a degenerate ring are skipped",
    "cityjson.other_geometry": (
        "{count} geometry object(s) of '{name}' of a type the reader does not keep were skipped"
    ),
    "cityjson.other_objects": (
        "{count} CityObject(s) of '{name}' of other types are not buildings and are not read"
    ),
    "citygml.buildings_skipped": "{count} building(s) skipped: {reason}",
    "citygml.malformed_numbers": "{count} polygon(s) in '{name}' with a malformed number were skipped",
    "citygml.degenerate_rings": "{count} ring(s) in '{name}' are degenerate and were skipped",
    "citygml.unknown_units": (
        "{count} measuredHeight(s) in '{name}' have a unit that is not read ('{unit}'); their height is the "
        "z range"
    ),
    "inspire.features_skipped": "{count} feature(s) skipped: {reason}",
    "inspire.drawn_as_parts": "{count} building(s) drawn as their parts, not whole",
    "inspire.malformed_numbers": "{count} polygon(s) with a malformed number were skipped",
    "inspire.degenerate_rings": "{count} ring(s) are degenerate and were skipped",
    "vector.order_swapped": (
        "'{name}': its coordinates lie outside the area of use of {crs} read as {order}, and inside it read "
        "as {other}; choose the coordinate order {other} in the import dialog"
    ),
    "cuzk.buildings_description": (
        "Building outlines from the national register of buildings, fetched in 2 km boxes. Storey counts are "
        "mostly absent from the data. Czech Republic only."
    ),
    "cuzk.buildings_boxes": (
        "{boxes} box(es) of {edge:g} m: at least {requests} request(s); an answer of {full_at} features is "
        "cut "
        "off and its box is halved up to {splits} times"
    ),
    "cuzk.buildings_shared_server": "the server is shared, so the requests run one at a time",
    "cuzk.buildings_heights": (
        "where the data has no storey count, the height comes from DMP 1G minus DMR 5G, else 9 m"
    ),
    "zabaged.description": (
        "Woods, scrub, tree rows, lakes, ponds and streams from the national topographic base map, fetched "
        "in "
        "4 km boxes. Czech Republic only."
    ),
    "zabaged.requests": (
        "{kind}: {boxes} box(es) of {edge:g} m, {types} type(s): at least {requests} request(s)"
    ),
    "zabaged.requests_over_limit": (
        "{kind}: {boxes} box(es) of {edge:g} m, {types} type(s): at least {requests} request(s); more than "
        "the limit of {limit}, not fetched"
    ),
    "zabaged.one_request": (
        "one request per box and type; a full box is halved up to {splits} times; the server is shared, so "
        "the requests run one at a time"
    ),
    "zabaged.no_fid": "{count} feature(s) of {layer} have no FID_ZBG and are skipped",
    "osm.description": (
        "Buildings, woods, scrub, tree rows, water bodies and streams from OpenStreetMap, fetched in 3 km "
        "boxes "
        "from the public Overpass server. That server is shared: use it gently."
    ),
    "osm.boxes": (
        "{boxes} box(es) of {edge:g} m: at least {requests} request(s) including one status read; a box that "
        "times out is halved up to {halvings} times"
    ),
    "osm.shared_server": (
        "the server is shared: one request at a time, and a fetch waits for a free slot first"
    ),
    "osm.answers_read": "{count} box answer(s) of {kind} were read",
    "las.no_points": "the file holds no points",
    "las.crs_unparsed": "the CRS record in the header could not be parsed ({error}: {detail})",
    "las.file_no_points": "{name}: the file holds no points",
    "las.no_class_points": "{name}: no points with classes {classes}; this file's classes are {present}",
    "las.no_valid_points": (
        "{name}: every point of the selected classes has the nodata height or is not finite"
    ),
    "las.outside_clip": "{name}: no points inside the clip region",
    # T-314: point clouds
    "pointcloud.not_las": "'{name}' is not a LAS or LAZ file",
    "pointcloud.not_text": (
        "'{name}' does not hold points as text: a line needs x y z, then an intensity, or red green blue, "
        "or both"
    ),
    "pointcloud.bad_line": "'{name}', line {line}: not a point like the lines before it: {text}",
    "pointcloud.not_finite": "'{name}', line {line}: a coordinate is not a number",
    "pointcloud.bad_numbers": "'{name}' holds a coordinate that is not a number",
    "pointcloud.bad_scale": "'{name}' scales its coordinates by {scale}, which must be above 0",
    "pointcloud.bad_offset": (
        "'{name}' says its points start at byte {offset}, but it has only {size} bytes; it may be cut short"
    ),
    "pointcloud.false_count": (
        "'{name}' says it holds {count} points, but there are {there}; it may be cut short"
    ),
    "pointcloud.cut": "'{name}' ends before its points do; it is cut short",
    "pointcloud.damaged": "'{name}' is damaged and cannot be read: {detail}",
    "pointcloud.too_many": "'{name}' holds {count} points, more than the limit of {limit}",
    "pointcloud.too_wide": (
        "'{name}' reaches more than {limit:g} km from its first point; import it with a clip, or check its "
        "coordinate system"
    ),
    "pointcloud.not_in_crs": "'{name}' has points that cannot be placed in the project's coordinate system",
    "pointcloud.no_space": (
        "'{name}' needs about {needed:.1f} GB of free disk space for its display tiles, and there are "
        "{free:.1f} GB"
    ),
    "pointcloud.child_reply": "'{name}' could not be read: the reading process gave no usable answer",
    "pointcloud.changed": "'{name}' changed while it was read; import it again",
    "pointcloud.decimal_comma": (
        "'{name}', line {line}: a comma beside blanks can be a decimal mark or part two numbers; write the "
        "decimals with a point, or part the columns with semicolons"
    ),
    # T-319: photogrammetric meshes
    "realitymesh.changed": "'{name}' or a file beside it changed while it was read; import it again",
    "realitymesh.too_many_parts": "'{name}' is made of more than {limit} parts; join them before the export",
    "realitymesh.not_a_mesh": "'{name}' is not a mesh this program reads",
    "realitymesh.no_triangles": "'{name}' holds no triangles",
    "realitymesh.file_too_large": "'{name}' is larger than {limit:g} GB; divide the mesh into several files",
    "realitymesh.too_many_triangles": (
        "'{name}' has {count} triangles, more than the {limit} one file may have; divide the mesh into "
        "several files"
    ),
    "realitymesh.too_many_vertices": "'{name}' has {count} vertices, more than the {limit} one file may have",
    "realitymesh.too_many_materials": "'{name}' has more than {limit} materials",
    "realitymesh.too_many_pictures": "'{name}' has more than {limit} pictures",
    "realitymesh.library_too_large": "'{name}' names the materials in '{file}', which is too large",
    "realitymesh.no_library": "'{name}' names the materials in '{file}', which is not in its folder",
    "realitymesh.late_library": (
        "'{name}', line {line}: the file of the materials (mtllib) must be named in the first megabyte"
    ),
    "realitymesh.path_outside": (
        "'{name}' names the file '{path}' outside its own folder; put the materials and the pictures beside "
        "the mesh and name them without a folder"
    ),
    "realitymesh.no_picture": "'{name}' needs '{picture}', which is not in its folder",
    "realitymesh.bad_picture": "'{name}': the picture '{picture}' is damaged, or it is no JPEG or PNG",
    "realitymesh.picture_type": "'{name}': the picture '{picture}' is no JPEG or PNG",
    "realitymesh.picture_too_large": "'{name}': the file of the picture '{picture}' is too large",
    "realitymesh.picture_pixels": (
        "'{name}': the picture '{picture}' has {width} × {height} pixels, more than {limit} on a side"
    ),
    "realitymesh.bad_numbers": "'{name}', line {line}: a coordinate is missing or is not a number",
    "realitymesh.bad_face": "'{name}', line {line}: not a face of three or more vertices that exist",
    "realitymesh.not_finite": "'{name}' holds a coordinate that is not a number",
    "realitymesh.bad_index": "'{name}' has a triangle with vertex {index}, but there are {there}",
    "realitymesh.false_count": (
        "'{name}' says it holds {count} where there are {there}; it may be cut short or damaged"
    ),
    "realitymesh.cut": "'{name}' ends before its data does; it is cut short",
    "realitymesh.damaged": "'{name}' is damaged and cannot be read: {detail}",
    "realitymesh.extension": (
        "'{name}' needs the extension {extension}, which this program does not read; export it without "
        "compression"
    ),
    "realitymesh.outside": "'{name}' keeps a part in another file; export it as one file",
    "realitymesh.bad_offset": "'{name}' does not give the place of the mesh as three numbers",
    "realitymesh.local_system": (
        "'{name}' gives the place of the mesh in '{crs}', which is no map projection this program knows, so "
        "it is not used"
    ),
    "realitymesh.other_crs": (
        "'{name}' gives the place of the mesh in {crs}, but the import is set to {chosen}; choose {crs}"
    ),
    "realitymesh.insertion_required": (
        "nothing says where '{name}' lies: give an insertion point and a rotation to place it"
    ),
    "realitymesh.crs_unnamed": (
        "the mesh does not name its coordinate system; choose the one its coordinates are in"
    ),
    "realitymesh.not_in_crs": "'{name}' cannot be placed in the project's coordinate system",
    "realitymesh.too_wide": "'{name}' is wider than {limit:g} km; check its unit and its coordinate system",
    "realitymesh.outside_clip": "{name}: no part of the mesh is inside the clip region",
    "realitymesh.no_space": (
        "'{name}' needs about {needed:.1f} GB of free disk space for its display tiles, and there are "
        "{free:.1f} GB"
    ),
    "realitymesh.child_reply": "'{name}' could not be read: the reading process gave no usable answer",
    "landxml.crs_unknown": "the file declares {crs}, which is not a coordinate reference system pyproj knows",
    "landxml.surface_no_faces": "surface '{surface}' has no faces and will be skipped",
    "landxml.unknown_unit": (
        "the linear unit '{unit}' is not recognised; set the length of one unit in metres if it is not "
        "the metre"
    ),
    "landxml.no_visible_faces": "{label}: the surface has no visible faces",
    "landxml.non_finite": (
        "{label}: dropped {vertices} vertices and {faces} faces with non-finite coordinates"
    ),
    "landxml.outside_clip": (
        "{label}: no triangle has a vertex inside the clip region (or all touch nodata heights)"
    ),
    "dxf.not_dxf": "'{name}' is not a DXF file",
    "dxf.no_geometry": "'{name}' holds no lines, points or texts to show",
    "dxf.is_dwg": "This is a DWG drawing. Save it as DXF in your CAD application, then import the DXF.",
    "dxf.too_big": "'{name}' is {size} bytes, more than the limit of {limit} bytes",
    "dxf.unreadable": "'{name}' is not a readable DXF file: {reason}",
    "dxf.cut_off": "'{name}' is not a readable DXF file: it is cut off or damaged",
    "dxf.too_many_vertices": (
        "the base map has more than {limit:,} vertices after the clip; clip it to a smaller region"
    ),
    "dxf.too_many_points": "the base map has more than {limit:,} points after the clip",
    "dxf.too_many_texts": "the base map has more than {limit:,} texts after the clip",
    "dxf.block_in_itself": "the block '{block}' refers to itself; the drawing is refused",
    "dxf.nested_too_deep": (
        "the block '{block}' is nested deeper than {limit} levels; the drawing is refused"
    ),
    # T-283: a drawing moved by picked points
    "dxf_move.pairs": "give one or two pairs of finite points: where the drawing is and where it belongs",
    "dxf_move.too_close": "the two points must be at least {limit} m apart, in the drawing and where they go",
    "dxf.repaired": "{name}: {repairs} repair(s) were made while the damaged drawing was recovered",
    "dxf.unknown_unit": (
        "{name}: the drawing gives no known unit ($INSUNITS {code}); its coordinates are read as metres"
    ),
    "dxf.block_undefined": "a block '{block}' is referred to but not defined; its insertions are skipped",
    "dxf.types_skipped": "{name}: the entities of these types are skipped: {listed}",
    "dxf.unit": "{name}: the drawing's unit is {unit}",
    "survey.no_height_attribute": (
        "the block '{block}' has no attribute '{attribute}' with a number; its Z gives the height"
    ),
    "survey.breaklines": (
        "{name}: {count} breakline(s) add their vertices to the surface; they are not enforced as "
        "constraints, so a triangle may cross them"
    ),
    "survey.types_not_read": "{name}: the entities of these types are not part of the survey: {listed}",
    "gpkg.layer_crs_unread": "layer '{layer}' declares a coordinate reference system pyproj does not read",
    "gpkg.layers_no_geometry": "{count} layer(s) have no geometry column and are not read",
    "gpkg.empty_features": "{count} feature(s) with no geometry, or an empty one, skipped",
    "gpkg.attributes_dropped": "{count} attribute value(s) dropped: binary values, nested or over the limits",
    "gpkg.layers_crs_differ": (
        "the layers declare different coordinate reference systems ({listing}); none is assumed"
    ),
    "osm.features_skipped": "{count} feature(s) skipped: {reason}",
    "osm.ring_skipped": "{count} {role} ring skipped: {reason}",
    "osm.rings_skipped": "{count} {role} rings skipped: {reason}",
    "osm.elements_ignored": "{count} element(s) ignored: {reason}",
    "osm.tags_dropped": (
        "{count} tag value(s) dropped: names over 64 characters, or tags past the first 32 of an element"
    ),
    "shp.cpg_unread": (
        "the .cpg names '{name}', which Python does not read: the attribute text is read as UTF-8, then "
        "{fallback}"
    ),
    "shp.prj_unread": "the .prj names a coordinate reference system pyproj does not read; none is assumed",
    "shp.null_shapes": "{count} null shape(s) skipped",
    "shp.deleted_records": "{count} deleted record(s) skipped",
    "shp.skipped": "{count} skipped: {reason}",
    "shp.ring_orientation": (
        "ring orientation disagrees with its nesting in some records: rings are read by containment, so an "
        "exterior may run counter-clockwise"
    ),
    "shp.library_note": "the reader reported: {text}",
    "shp.more_shapes": (
        "the .shp holds more than {records} shape(s) and the .dbf {records} record(s): the first {count} are "
        "read"
    ),
    "shp.counts_differ": (
        "the .shp holds {shapes} shape(s) and the .dbf {records} record(s): the first {count} are read"
    ),
    "shp.fallback_encoding": (
        "the attribute text is not UTF-8 and no .cpg names its encoding: it is read as {fallback}"
    ),
    # T-264: a gauge outline read from a drawing or a table (`vector/gauge_outline.py`)
    "gauge.format": "'{name}' is not a DXF or a CSV file: a gauge outline is read from a .dxf or a .csv",
    "gauge.units": (
        "'{name}' is drawn in {units} ($INSUNITS {code}): a gauge outline is read in metres; save the "
        "drawing in metres"
    ),
    "gauge.open": (
        "the polyline on layer '{layer}' of '{name}' is open: a gauge outline is a closed polyline"
    ),
    "gauge.no_outline": "'{name}' has no polyline on layer '{layer}'",
    "gauge.ambiguous": (
        "'{name}' has {count} closed polylines, on the layers {layers}: choose the layer of the outline"
    ),
    "gauge.too_few": "the outline has {count} distinct points: a gauge needs at least {least}",
    "gauge.too_many": "the outline has {count} points, more than the {limit} a gauge may hold",
    "gauge.out_of_range": (
        "the point ({y}, {z}) lies more than {limit} m from the track: the outline is in metres from the "
        "track centre and the top of rail"
    ),
    "gauge.self_crossing": "the outline crosses itself at its edge {index}",
    "gauge.bad_row": "line {line} of '{name}' is not a pair of numbers: an offset and a height in metres",
    "gauge.too_large": "'{name}' is {bytes} bytes, more than the {limit} bytes an outline table may be",
    # T-297: a file no reader takes
    "source.empty_file": "'{name}' is empty: export or download it again",
    "source.not_recognised": "no registered reader recognises '{name}'",
}
