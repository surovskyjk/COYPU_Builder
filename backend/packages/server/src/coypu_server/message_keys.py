"""The keyed sentences of the server (ADR 0019, T-184): the refusals the request handlers send.

A refusal is built from a `MessageError` (the kernel's keyed error). `refusal` gives its wire error
with the key and the named values, and `refusal_of` does the same for an error that may or may not be
keyed. The English of a key is byte-identical to the sentence the handler produced before it was keyed.
Keys that io-gis owns are rendered from io-gis's table, never copied here, so one key has one template.
"""

from __future__ import annotations

from typing import Final

from coypu_kernel.extras import SYNC_COMMAND
from coypu_kernel.messages import MessageError, keyed
from coypu_protocol.messages import ErrorCode
from coypu_server.errors import ProtocolError

MESSAGES: Final[dict[str, str]] = {
    # the project's own file (T-342)
    "project.file_replaced": (
        "'{name}' was replaced on disk while it was open, so nothing was saved; save under another name, "
        "or overwrite the new file"
    ),
    # the linked files of a project (T-312, ADR 0032): the states, and the refusals of their commands
    "reference.not_checked": "it was not looked at yet in this session",
    "reference.no_answer": "'{name}' did not answer in time; it is looked at again by the next check",
    "reference.being_written": "'{name}' is being written; check it again once that is done",
    "reference.place_unknown": "this computer does not know where '{name}' is; locate it",
    "reference.root_unmapped": "'{name}' is under the root '{root}', which has no folder on this computer",
    "reference.link_unusable": "the link of '{name}' is not one a file can have",
    "reference.link_outside": (
        "the link of '{name}' leaves the project's folder, and nobody confirmed it on this computer; locate "
        "it to confirm"
    ),
    "reference.link_redirected": (
        "the link of '{name}' leads through a symbolic link or a junction, which is not followed; locate the "
        "file itself"
    ),
    "reference.file_missing": "'{name}' is not where its link says",
    "reference.root_unreachable": (
        "the folder or the drive of '{name}' cannot be reached now; it is looked at again by the next check"
    ),
    "reference.unreadable": "'{name}' is there and could not be read: {reason}",
    "reference.file_changed": (
        "'{name}' has another content than the project recorded; reload it to take the new one"
    ),
    "reference.file_beside": "'{beside}' appeared beside '{name}' and changes how it is read; reload it",
    "reference.no_reading": "this computer keeps no reading of it, and {reason}",
    "reference.read_differently": (
        "this version reads its linked file differently; reload it to take the new reading"
    ),
    "reference.stays_behind": (
        "these linked files stay in the project's old folder: {names}. Whoever gets only the new folder will "
        "miss them"
    ),
    "reference.unknown_source": "no source has the id '{source_id}'",
    "reference.no_files": "'{name}' keeps no files, so it has no storage to change",
    "reference.unknown_storage": "'{storage}' is not a storage: one of {storages}",
    "reference.unknown_place": (
        "'{place}' is not a place for linked files: beside the project, or where they are now"
    ),
    "reference.already": "'{name}' is already {storage}",
    "reference.not_linked": "'{name}' is embedded in the project, so it has no link",
    "reference.not_ok": "'{name}' cannot be embedded: {reason}",
    "reference.too_large": "'{name}' cannot be embedded: {reason}",
    "reference.project_not_saved": (
        "save the project first: its linked files are written to a folder beside it"
    ),
    "reference.folder_not_absolute": "the folder must be an absolute path",
    "reference.folder_missing": "the folder does not exist, or is not a folder",
    "reference.folder_too_large": "the folder holds more than {limit} files; name one closer to the files",
    "reference.name_taken": "the folder already holds another '{name}'; name another folder",
    "reference.changed_while_copied": "'{name}' changed while it was copied; try again",
    "reference.io_failed": "the files could not be read or written: {reason}",
    "reference.no_crs": "project has no CRS; set one first",
    "reference.write_failed": "'{name}' could not be written: {reason}",
    "reference.settings_failed": (
        "this computer's settings of the linked files could not be written: {reason}"
    ),
    "reference.locate_one": "give either a folder or the files, not both and not neither",
    "reference.locate_unknown_file": "'{source}' has no linked file named '{name}'",
    "reference.not_found": "no file with the content of '{name}' was found there",
    "reference.other_content": "'{name}' has another content than the project recorded",
    "reference.nothing_to_reload": "the files of '{name}' are the ones the project recorded",
    "reference.cannot_reload": "'{name}' cannot be reloaded: {reason}",
    "reference.info_field": "the field '{field}' is not valid: a text of at most {limit} characters",
    "reference.info_status": "'{status}' is not a status: one of {statuses}, or none",
    "reference.root_name": (
        "'{name}' is not a name for a root: 1 to 40 lower-case letters, digits, '-' and '_', beginning with "
        "a letter, and not 'project'"
    ),
    "reference.undo_needs_file": (
        "this step brings back an earlier content of '{source}', which the project no longer holds: "
        "{reason}. Nothing was changed"
    ),
    "reference.pack_form": "'{form}' is not a form of a pack: 'folder', 'zip' or 'single'",
    "reference.pack_suffix": "a pack of the form '{form}' is written to a file that ends in {suffix}",
    "reference.pack_folder_used": "the folder of a pack must be new or empty",
    "reference.pack_own_file": "a pack cannot be written over the project itself",
    "reference.pack_exists": "'{name}' exists already; it is replaced only when you say so",
    "reference.pack_too_large": "'{name}' is left out: {reason}",
    # the check report's file (T-293)
    "check_report.bad_format": "the check report is written as xlsx or pdf, got '{format}'",
    "check_report.no_run": "the checks were not run yet; run them first",
    "check_report.stale": (
        "the project was changed after these checks ran; the report says so on its first page"
    ),
    # the map's scale, the setting-out table and the height systems (T-309)
    "map_scale.no_projection": (
        "the project's coordinates are not on a map projection, so a length on the ground and on the map "
        "cannot be compared"
    ),
    "map_scale.no_place": "the project has no track and no base point yet; give a point",
    # T-344: a project that is open read-only: the refusal of a change or a save, by its reason
    "project.read_only_for_reading": (
        "'{name}' was opened for reading, so it cannot be changed or saved: save it under another name "
        "to work in a copy"
    ),
    "project.read_only_file": (
        "the file of '{name}' is marked read-only, so it cannot be changed or saved: save it under "
        "another name to work in a copy"
    ),
    "project.read_only_folder": (
        "the folder of '{name}' cannot be written, so the project cannot be changed or saved: save it "
        "under another name to work in a copy"
    ),
    "project.read_only_lock_busy": (
        "another program was opening '{name}' at the same time, so it cannot be changed or saved: save "
        "it under another name to work in a copy"
    ),
    "project.read_only_locked": (
        "'{name}' is open for editing elsewhere (process {pid} on {host}, user {user}, since {since}), "
        "so it cannot be changed or saved: save it under another name to work in a copy"
    ),
    "project.read_only_locked_unknown": (
        "'{name}' is open for editing in another program, so it cannot be changed or saved: save it "
        "under another name to work in a copy"
    ),
    # T-344: what an open says about the lock of the file
    "open.read_only_for_reading": (
        "'{name}' was opened for reading: it takes no lock, so its changes are refused. Open it again "
        "without reading only to edit it."
    ),
    "open.read_only_file": (
        "The file '{name}' is marked read-only, so it is open read-only. To edit it, save it under "
        "another name."
    ),
    "open.read_only_folder": "This folder cannot be written, so '{name}' is open read-only.",
    "open.read_only_lock_busy": (
        "'{name}' is open read-only: its lock is being written by another process. Changes are refused;"
        " reopen the file to edit it once that process has finished."
    ),
    "open.read_only_locked": (
        "'{name}' is open read-only: pid {pid} on {host} (user {user}) since {since} holds its lock. "
        "Changes are refused; reopen the file to edit it once that process has closed it. If that "
        "process is gone, delete the lock file '{lock}' by hand."
    ),
    "open.read_only_locked_unknown": (
        "'{name}' is open read-only: a process whose lock record is unreadable holds its lock. Changes "
        "are refused; reopen the file to edit it once that process has closed it. If that process is "
        "gone, delete the lock file '{lock}' by hand."
    ),
    "open.stale_lock": (
        "'{name}': its lock was left by pid {pid} on {host} (user {user}) since {since}, which has "
        "stopped; the lock is taken over"
    ),
    "open.stale_lock_unknown": (
        "'{name}': its lock was left by a process whose lock record is unreadable, which has stopped; "
        "the lock is taken over"
    ),
    "open.parallel_outdated": (
        "the parallel track '{name}' was derived by an earlier version of Builder: on grades in curves its "
        "heights are up to {mm:.0f} mm from those of its reference; edit it and press Derive again"
    ),
    "setting_out.unknown_design": "there is no track '{id}' in the active variant",
    "setting_out.bad_points": "the points are main, interval or both, got '{points}'",
    "setting_out.bad_line": "a line is the axis, the left rail or the right rail, got '{line}'",
    "setting_out.no_line": "choose a line: the axis, a rail or an offset",
    "setting_out.bad_offsets": "at most {count} offsets, each within {limit:g} m of the axis",
    "setting_out.bad_interval": "the interval lies between {low:g} and {high:g} m",
    "setting_out.too_many": "the table would hold more than {limit} points; choose a longer interval",
    "setting_out.bad_format": "the setting-out table is written as csv, xlsx or pdf, got '{format}'",
    "setting_out.bad_order": "the order of the coordinates is EN or YX, got '{order}'",
    "setting_out.order_not_krovak": (
        "Y and X, both positive, are the coordinates of the Křovák grid (EPSG:5514); the project is in "
        "'{grid}', so choose E, N of the project"
    ),
    "setting_out.bad_decimals": "the coordinates have 0 to {limit} decimals",
    "setting_out.no_height_system": (
        "the project names no height system, so the file says its heights are not named"
    ),
    "import.heights_unknown": (
        "'{name}' does not say which height system its heights are in; they are read as {project}. Ask who "
        "made the data"
    ),
    "import.heights_differ": (
        "the heights of '{name}' are {system} and the project's are {project}; they are read as they are, "
        "with no correction"
    ),
    "import.heights_differ_by": (
        "the heights of '{name}' are {system} and the project's are {project}: usually {low:+.2f} to "
        "{high:+.2f} m apart. They are read as they are, with no correction"
    ),
    # a section region's targets and daylight surface (T-260)
    "section.daylight_surface": (
        "'{surface}' is not a surface a region can daylight to: name 'stack', a terrain source or another "
        "design"
    ),
    "section.no_surface_data": "no data in {surface}: the daylight finds no ground there",
    "section.targets_unknown_design": "no design '{design}' in the active variant",
    # a design's track category and station ranges (T-285)
    "design.category_unknown": "'{category}' is not a track category: one of {categories}, or none",
    "design.station_range": (
        "a station range runs upwards within the design, from {start:.3f} m to {end:.3f} m; got "
        "{station_from:g} m to {station_to:g} m"
    ),
    "design.station_ranges_max": "a design has at most {limit} station ranges, got {count}",
    # a street's carriageway (T-265)
    "alignment.paved_widths_unknown": "no alignment '{alignment}' in the active variant",
    "section.target_missing": (
        "a point's target is missing from station {station_from:.3f} m to {station_to:.3f} m: its points "
        "keep their own offsets there"
    ),
    # T-317: a double-track region whose other track lies elsewhere than declared, or is missing
    "section.spacing_differs": (
        "region {region}: the other track lies {real:.3f} m away and the section declares {declared:.3f} m, "
        "from station {station_from:.3f} m to {station_to:.3f} m; the volumes follow the real {real:.3f} m"
    ),
    "section.spacing_not_followed": (
        "region {region}: the other track lies {real:.3f} m away and the section is drawn for "
        "{declared:.3f} m, from station {station_from:.3f} m to {station_to:.3f} m, so its volumes are "
        "wrong: set the track spacing in the region's parameters, or take the section from its pack again"
    ),
    "section.second_track_missing": (
        "region {region}: the second track is missing from station {station_from:.3f} m to "
        "{station_to:.3f} m; the section of one track is laid there"
    ),
    "section.second_track_left_out": (
        "region {region}: the second track is missing from station {station_from:.3f} m to "
        "{station_to:.3f} m; the section lays nothing on that side there, so its volumes are too small: "
        "take the section from its pack again, or give that stretch a single-track section"
    ),
    # T-302: why a corridor has no volumes while a terrain of the project is not there
    "corridor.terrain_not_available": (
        "the terrain '{name}' is not available, so no volume is computed: re-import it, or hide it to use "
        "the other terrain, then build the corridor again"
    ),
    # T-317: why an object or a structure takes no height from the ground meanwhile
    "ground.terrain_not_available": (
        "a terrain of the project is not available, so no height is taken from the ground: re-import it, or "
        "hide it to use the other terrain"
    ),
    "envelope.no_project_crs": "project has no CRS; import an alignment first",
    # T-259: the opacity of an imagery source (source.update)
    "source.opacity_not_imagery": (
        "'{name}' is neither imagery nor a photogrammetric mesh, so it has no opacity"
    ),
    "source.opacity_range": "opacity must be a number from 0 to 1, got {opacity}",
    "envelope.no_alignments": "project has no alignments",
    "envelope.unknown_alignment": "no alignment has the id '{alignment_id}'",
    "envelope.alignment_ids_empty": "name at least one alignment",
    "envelope.epsg_required": "the project CRS has no EPSG code; pass epsg",
    "envelope.overwrite_refused": (
        "cannot write {path}: refusing to overwrite existing file(s): {names}; "
        "set overwrite (CLI: --force) to replace"
    ),
    "envelope.cannot_write": "cannot write {path}: {reason}",
    "output.path_not_absolute": "path must be absolute, got '{path}'",
    "output.path_in_repository": "path must be outside the repository ({root}): '{path}'",
    # T-228: the glTF scene export (ADR 0028 §6)
    # T-283: a drawn line as a design
    "from_line.tolerance": "the tolerance must be from {low} to {high} m, got {value}",
    "from_line.unknown_line": "'{name}' has no line {line}",
    "from_line.point_or_key": "give a point (e and n), or a source with the key of its line",
    "from_line.radius": "the point must be finite and the radius above 0 and at most {limit} m",
    "from_line.station": "the first station must be a finite number",
    "from_line.infeasible": "the line cannot be a design: {reason}",
    "dxf_move.source": "only a DXF drawing can be moved; '{name}' is not one",
    "dxf_move.snap": "the snap distance must be from 0 to {limit} m",
    # T-283: the model as one DXF, and what it leaves out
    "dxf_model.dimension": "the dimension '{dimension}' is not 2d or 3d",
    "dxf_model.layer_key": "'{layer}' is not a layer of the model export, or it is given twice",
    "dxf_model.no_layers": "every layer is off: switch at least one on",
    "dxf_model.range": "a station range needs one alignment and a start below its end",
    "dxf_model.number_range": "{name} must be from {low} to {high}, got {value}",
    "dxf_model.unknown_design": "no design has the id {id} in this variant",
    "dxf_model.nothing": "there is nothing to write: the chosen layers and range hold no content",
    "dxf_model.outside_range": "the range lies outside the alignment",
    "dxf_model.design_infeasible": "the design cannot be evaluated, so its track is not written",
    "dxf_model.corridor_not_built": (
        "the corridor is not built, so its break lines are not written: build it, then export again"
    ),
    "dxf_model.junction_unsolved": "a junction does not solve, so it is not written",
    "dxf_model.structure_no_plan": "the structure has no plan outline yet",
    "dxf_model.object_without_track": "objects whose track is missing are not written",
    "dxf_model.no_terrain": "the project has no terrain, so the ground is not written",
    "dxf_model.no_ground_area": "no alignment is written, so there is no area to take the ground from",
    "dxf_model.contours_coarsened": "the area is large: the contours are drawn from a grid of {step} m",
    "dxf_model.triangles_coarsened": "the area is large: the ground's triangles are {step} m wide",
    "dxf_model.triangles_need_3d": "the ground's triangles are written in a 3D file only",
    "gltf.path_suffix": "the output file {path} must end in .glb",
    "gltf.overwrite_refused": "{path} exists; set overwrite to replace it",
    "gltf.cannot_write": "cannot write {path}: {reason}",
    "gltf.unknown_variant": "no variant has the id {id}",
    "gltf.bad_extent": (
        "give the extent as one box, one polygon or one stretch of an alignment, with a box of min below max"
    ),
    "gltf.bad_margin": "the margin around the stretch must be from 0 to {limit} m",
    "gltf.no_stretch": "the alignment has no length between these stations in this variant",
    "gltf.polygon_needs_gis": f"a polygon extent needs the backend's gis extra: run {SYNC_COMMAND}",
    "gltf.no_extent": "the variant has no alignment to take an extent from; give an extent",
    "gltf.unsupported_layer": (
        "{layer} is not a layer the glTF export writes; use terrain, context, tracks, corridors, junctions, "
        "objects, structures or systems"
    ),
    "gltf.bad_sun": "the sun needs a direction that is not zero and an illuminance that is not negative",
    # T-291: what a glTF file leaves out
    "gltf.outside_extent": "what lies outside the range is not written",
    "gltf.corridor_not_built": "the corridor is not built, so it is not written: build it, then export again",
    "gltf.object_without_item": "an object whose library item is missing is not written",
    "gltf.structure_not_shown": "a structure that cannot be laid out is not written",
    "gltf.vegetation": "trees and shrubs are not written: the app draws them with models of its own",
    "gltf.cables": "cables and their routes are not written to a glTF file",
    "gltf.drainage": "the drainage is not written to a glTF file",
    "gltf.labels": "place labels are not written to a glTF file",
    "gltf.no_terrain": "the project has no terrain in the range, so no ground is written",
    "gltf.no_materials": "the material table shared/materials.json is not in this checkout",
    "junction.mode_mismatch": (
        "the design '{design}' is in mode '{design_mode}', but the junction family '{family}' takes designs "
        "in mode '{family_mode}'"
    ),
    "recipe.step_shape": (
        "a step names one method, with optional 'as' and 'wait'; this step names {count} methods"
    ),
    "recipe.unknown_method": "unknown method '{method}'",
    "recipe.method_excluded": "method '{method}' cannot be named in a recipe: {reason}",
    "recipe.step_params": "the params of '{method}' must be a mapping",
    "recipe.symbol_undefined": "'{symbol}' is used before a step names it with 'as'",
    "recipe.symbol_duplicate": "the symbol '{symbol}' names two steps; each 'as' name is used once",
    "recipe.symbol_no_id": "the step named '{symbol}' created no entity to name",
    "recipe.symbol_no_field": "the step named '{symbol}' has no field '{field}'",
    "recipe.data_unset": "the recipe needs the variable {variable}, which is not set",
    "recipe.path_outside": (
        "'{path}' leaves the recipe's folder; only a path under the data folder (COYPU_DATA) may do that"
    ),
    "recipe.file_missing": "the file '{path}' does not exist",
    "recipe.file_name": "a file reference must name a file, as text",
    "recipe.export_shape": "an export names one kind, with its options; this export names {count} kinds",
    "recipe.unknown_export": "unknown export '{kind}'",
    "recipe.export_options": "the options of export '{kind}' are not valid: {message}",
    "build.output_exists": "'{path}' exists; give --force to replace it",
    "build.output_folder": "the folder of '{path}' does not exist",
    "build.output_suffix": "the project file must end in {suffix}, got '{path}'",
    "build.step_failed": "step {index} (line {line}), {method}: {message}",
    "build.export_failed": "export '{kind}' failed: {message}",
    "build.time": "--time must be an ISO 8601 date and time, got '{text}'",
    # T-231 B: the history as a recipe, the ids a step made, and an export's validation
    "recipe.untracked_entry": (
        "history entry {seq} was not made by a command, so the history cannot be written as a recipe"
    ),
    "recipe.file_unavailable": (
        "history entry {seq} ({method}) read a file the project does not keep, so a recipe cannot repeat it"
    ),
    "recipe.no_crs": "the project has no coordinate system, which a recipe's project needs",
    "recipe.export_suffix": "the recipe file must end in .yaml or .yml, got '{path}'",
    "recipe.export_exists": "'{path}' exists; set overwrite to replace it",
    "recipe.cannot_write": "cannot write {path}: {reason}",
    "recipe.symbol_needs_seed": (
        "'{symbol}' names an id by the order its step made it, which only a seeded build can repeat; "
        "build without --id-seed random"
    ),
    "build.validation_failed": "the {kind} export is not valid: {count} finding(s), the first: {first}",
    # the work breakdown structure (T-210, ADR 0027 §6); the template's own refusals are the design package's
    "wbs.bad_code": "a code is 1 to 32 characters: a letter or a digit, then letters, digits, '.', '_' or "
    "'-'",
    "wbs.bad_name": "a name is 1 to 200 characters",
    "wbs.code_taken": "the code '{code}' is already used in the tree",
    "wbs.unknown_node": "no WBS node '{id}' in the project",
    "wbs.unknown_entity": "'{id}' is not a design row of the project",
    "review.bad_title": "a title is 1 to {limit} characters, with no control character",
    "review.bad_description": "a description is at most {limit} characters",
    "review.bad_text": "a comment is 1 to {limit} characters, with no control character "
    "but tabs and line breaks",
    "review.bad_word": "'{field}' is 1 to {limit} characters, with no control character",
    "review.bad_label": "a label is 1 to {limit} characters, with no control character",
    "review.bad_labels": "a topic takes at most {limit} labels",
    "review.bad_stage": "a stage is at most {limit} characters",
    "review.bad_name": "a name is 1 to {limit} characters, with no control character",
    "review.bad_author": "an author is 1 to {limit} characters, with no control character",
    "review.origin_made_here": "a topic made here has the origin app or vr, not '{origin}'",
    "review.id_not_entity": "'{text}' is not an entity id",
    "review.sha_not_digest": "'{text}' is not a SHA-256 (64 lower-case hexadecimal digits)",
    "review.bad_pin": "a pin is three finite numbers: easting, northing and height",
    "review.camera_form": (
        "'{kind}' is not a valid camera: perspective takes a field of view, orthogonal a scale"
    ),
    "review.camera_value": "the camera's {name} is not a finite number in its range",
    "review.camera_zero": "the camera's {name} is a zero vector",
    "review.no_ids": "give at least one review topic id",
    "review.unknown_topic": "no review topic has the id {id}",
    "review.snapshot_unknown": "no snapshot has the SHA-256 {sha256}: attach it first, or it has expired",
    "review.snapshot_missing": "the project holds no snapshot with the SHA-256 {sha256}",
    "review.bad_parts": "a snapshot has 1 to {max} parts, and part {part} of {parts} is not one of them",
    "review.part_out_of_order": "part {part} came out of order: the next part of this upload is {next}",
    "review.part_too_large": "part {part} holds {size} bytes, more than 512 KiB",
    "review.not_png": "the snapshot is not a PNG",
    "review.snapshot_too_large": "a snapshot holds at most {limit} bytes (15 MiB)",
    "review.field_required": "'{field}' cannot be cleared: a review topic keeps its {field}",
    # T-229 B: the BCF 3.0 exchange (ADR 0028 §5)
    "review.bcf_not_found": "no BCF archive at {path}",
    "review.bcf_suffix": "the output file {path} must end in .bcf or .bcfzip",
    "review.bcf_overwrite_refused": "{path} exists; set overwrite to replace it",
    "review.no_check_run": "no check run has finished: run the checks before exporting issues as topics",
    "review.unknown_issue": "the newest check run has no issue with the id {id}",
    "wbs.in_use": "{count} design rows use the node or its descendants: reassign them to another node first",
    "wbs.move_into_self": "a node cannot move under itself or under one of its descendants",
    "wbs.reassign_into_subtree": "the node that takes the rows cannot be one of the nodes being deleted",
    "wbs.apply_one_of": "give exactly one of the template's text, its hash and a built-in template's name",
    "wbs.builtin_unknown": "the backend ships no WBS template named '{name}'",
    "wbs.template_unknown": "the project holds no WBS template with hash '{hash}'",
    "wbs.definition": "the WBS template does not load (line {line}, column {column}): {message}",
    "sheet.set_name": "a sheet set's name is 1 to 200 characters, without control characters",
    "sheet.title": "a sheet's title is 1 to 200 characters, without control characters",
    "sheet.fields": "a sheet holds at most {limit} user fields",
    "sheet.field_key": "the field key '{key}' is not valid: a letter, then letters, digits, '.' or '_'",
    "sheet.field_value": "the value of the field '{key}' is too long or holds a control character",
    "sheet.revision": "a revision is a rev of 1 to 16 characters, a YYYY-MM-DD date and no control "
    "characters",
    "sheet.revision_count": "a sheet holds at most {limit} revisions",
    "sheet.number_range": "a sheet's number is 1 to {limit}",
    "sheet.number_taken": "the sheet number {number} is already used in the set",
    "sheet.position": "the position {position} is outside the set, which holds {last} sheets",
    "sheet.unknown_variant": "no variant has the id '{id}'",
    "sheet.unknown_set": "no sheet set has the id '{id}'",
    "sheet.unknown_sheet": "no sheet has the id '{id}'",
    "sheet.unknown_viewport": "no viewport has the id '{id}'",
    "sheet.reorder_set": "the new order must name every sheet of the set once",
    "sheet.viewport_limit": "a sheet holds at most {limit} viewports",
    "drawing.definition_kind": "the definition '{ref}' is a {actual}, not a {expected}",
    "drawing.definition_unknown": "no template or style has the reference '{ref}'",
    "drawing.definition_schema": "the schema '{schema}' is not one this build reads",
    "drawing.set_name": "a drawing set's name is 1 to 200 characters",
    "drawing.definition": "line {line}, column {column}: {message}",
    "drawing.too_large": "the drawing has {points} points, more than the {limit} it may hold",
    "drawing.face": "the face '{face}' is not regular or bold",
    "drawing.pick_point": "a pick needs a finite paper point and a snap radius above zero",
    "drawing.pick_viewport": "the sheet has no viewport '{id}'",
    "drawing.pick_kind": "a pick reads a plan viewport, not a {kind} viewport",
    "drawing.pick_not_composed": "the sheet '{id}' must be composed before a point on it can be picked",
    # T-220: drawing sets and the export (ADR 0023 §2 and §9, ADR 0010)
    "drawing.set_alignment": "the variant holds no design with the id '{id}' to draw a set of",
    "drawing.set_changed": "the project changed while the set was planned; generate it again",
    "drawing.export_format": "the format '{format}' is not pdf, dxf, svg or png",
    "drawing.export_no_sheets": "give the sheets to export, or a sheet set with sheets",
    "drawing.export_both": "give the sheets or a sheet set, not both",
    "drawing.export_duplicate": "the sheet '{id}' is named twice",
    "drawing.export_suffix": "a {format} export is written to a {expected} file, not '{path}'",
    "drawing.export_no_folder": "no such folder: '{path}'",
    "drawing.export_is_folder": "'{path}' is a folder; give a file name",
    "drawing.export_overwrite": "'{path}' exists; set overwrite to replace it",
    "drawing.export_time": "the time '{time}' is not an ISO 8601 date and time",
    # the scene's sun (T-234, ADR 0025 §2): the project's place and the time of `scene.sun`
    "scene.sun.no_location": "the project has no CRS or base point, so it has no place for the sun",
    "scene.sun.naive_time": "the time '{time}' has no zone; give it as UTC, such as 2026-06-21T13:00:00Z",
    "scene.sun.bad_time": "the time '{time}' is not an ISO 8601 date and time",
    # the price lists and the estimate (T-212, ADR 0027 §5)
    "pricelist.import_one_of": "give the price list's path or its text, not both and not neither",
    "pricelist.path_not_absolute": "the price list's path must be absolute, got '{path}'",
    "pricelist.no_file": "no such file: '{name}'",
    "pricelist.too_large": "the price list '{name}' holds more than {limit} bytes",
    "pricelist.not_text": "the price list '{name}' is not UTF-8 text",
    "pricelist.cannot_read": "cannot read the price list '{name}': {reason}",
    "pricelist.definition": "the price list does not load (line {line}, column {column}): {message}",
    "pricelist.unknown": "no price list has the hash '{hash}'",
    "pricelist.none_active": "the project has no active price list: import one and make it active first",
    "estimate.no_quantities": (
        "no quantities are held for the variant '{variant}'; compute its quantities before an estimate"
    ),
    # T-246: a dense models tile is answered in parts
    "context.mesh_part": "{name} is answered in {parts} part(s), so it has no part {part}",
    # T-235 B: the camera paths (ADR 0025 §4); the spec's own refusals are the design package's
    # T-282: the cables
    "cable.unknown": "the active variant has no cable route or cable with the id {id}",
    "cable.unknown_type": "there is no cable route type '{ref}'",
    "cable.unknown_end": "the active variant has no placed object with the id {id}",
    "cable.no_track": "the active variant has no design with the id {id}",
    "cable.station_outside": "station {station:.3f} m lies outside the design ({start:.3f} m to {end:.3f} m)",
    "cable.bad_piece": "'{kind}' is not a kind of route piece: along, cross or points",
    "cable.bad_level": "'{level}' is not a level of a route piece: track or ground",
    "cable.bad_number": "the cable's '{name}' is out of range",
    "cable.bad_name": "a name has at most {limit} characters and no control character",
    "cable.bad_system": "'{system}' is not a cable system",
    "cable.bad_cores": "a cable has 1 to {limit} cores",
    "cable.bad_role": "'{role}' is not a role of a placed object",
    "cable.bad_mode": "'{mode}' is not a way to connect objects: each or loop",
    "cable.same_ends": "a cable cannot start and end at the same object",
    "cable.too_short": "a piece of a cable route has no length",
    "cable.too_many_points": "a piece of a cable route has at most {limit} points",
    "cable.piece_count": "a cable route has 1 to {limit} pieces",
    "cable.no_path": "the cable route has no piece on a design or on the ground",
    "cable.nothing_to_connect": "there is no object to connect: choose some, or a wider range",
    "cable.nothing_to_delete": "choose a cable route or a cable to delete",
    # T-330: the drainage
    "drainage.unknown": "the active variant has no drainage node or link with the id {id}",
    "drainage.unknown_part": "there is no drainage part '{ref}'",
    "drainage.unknown_node": "there is no drainage node with the id {id}",
    "drainage.unknown_culvert": "the active variant has no culvert with the id {id}",
    "drainage.no_track": "the active variant has no design with the id {id}",
    "drainage.station_outside": (
        "station {station:.3f} m lies outside the design ({start:.3f} m to {end:.3f} m)"
    ),
    "drainage.bad_kind": "'{kind}' is not a kind of drainage node or link",
    "drainage.bad_level": "'{level}' is not a way to give the level '{name}'",
    "drainage.no_ground": "no ground is known at the point to measure its depth from: put it beside a track",
    "drainage.level_needs_track": "the level '{level}' needs a node on a track",
    "drainage.bad_number": "the drainage value '{name}' is out of range",
    "drainage.bad_name": "a name has at most {limit} characters and no control character",
    "drainage.bad_course": "'{course}' is not a course this link can take: straight or along",
    "drainage.bad_side": "'{side}' is not a side of the track: L or R",
    "drainage.part_needed": "a {kind} needs a part",
    "drainage.wrong_part": "a {kind} cannot take the part '{part}', which is a {form}",
    "drainage.same_ends": "a link cannot start and end at the same node",
    "drainage.same_station": "'{name}' would start and end at one station of its track",
    "drainage.not_on_one_track": "'{name}' runs beside a track, so both its nodes must stand on that track",
    "drainage.no_points": "a {kind} cannot run through points here: only a straight ditch or channel can",
    "drainage.no_place": "'{name}' has no place: give a station of a track, or an easting and a northing",
    "drainage.link_too_long": "'{name}' would be {length:.0f} m long; a link has at most {limit:.0f} m",
    "drainage.where_on_link": "say where on '{name}' the node goes: a point or a distance from its upper end",
    "drainage.too_many_points": "a link has at most {limit} points",
    "drainage.element_count": "one step adds 1 to {limit} nodes and links",
    "drainage.id_taken": "the id {id} names more than one node",
    "drainage.cannot_split": "'{name}' cannot be split: its levels are not known, or it is a culvert",
    "drainage.off_the_link": "{at:.3f} m does not lie on '{name}', which is {length:.3f} m long",
    "drainage.build_corridor": "build the corridor of '{track}' first: its sections hold the ditches",
    "drainage.no_section_ditch": "the sections of '{track}' have no ditch",
    "drainage.node_in_use": ("links use the node '{name}': delete them with it, or join the two into one"),
    "drainage.cannot_join": (
        "the links at '{name}' cannot be joined: it takes one that runs in and one of the same kind that "
        "runs out"
    ),
    "drainage.nothing_to_delete": "choose a node or a link to delete",
    "camera_path.unknown": "no camera path has the id {id}",
    "camera_path.unknown_alignment": (
        "the camera path names the alignment {id}, which the variant does not hold"
    ),
    "camera_path.unknown_run": "the camera path names the run {id}, which the project does not hold",
    "camera_path.missing_source": (
        "the camera path {id} rides an alignment or a run that is gone; choose another one for it"
    ),
    "camera_path.run_without_trainset": "the run {id} names no trainset, so a camera cannot ride it",
    "camera_path.run_without_alignment": "the run {id} names no alignment, so a camera cannot ride it",
    # T-295: the service plans; the spec's own refusals are the design package's
    "run_plan.unknown": "the variant holds no service plan with the id {id}",
    "run_plan.unknown_run": "the project holds no run with the id {id}",
    "run_plan.unusable_run": (
        "the run {id} names no trainset, or no alignment of the active variant, so it cannot be a service"
    ),
    # T-311: the timetables; the model's own refusals and the check's issues are the design package's
    "timetable.unknown": "the variant holds no timetable with the id {id}",
    "timetable.unreadable": "the stored timetable cannot be read: {reason}",
    "timetable.unknown_line": "the timetable holds no line with the id {id}",
    "timetable.no_day_type": "the timetable has no day type '{code}'",
    "timetable.no_direction": "line {line} does not run in that direction",
    "timetable.nothing_to_drop": "the timetable holds no {name} with the id {id}, so it cannot be deleted",
    "timetable.too_many_trains": "the window has more than {limit} trips; choose a shorter one",
    "timetable.too_uneven": (
        "the window's trips make {count} services, more than {limit}; choose a shorter one"
    ),
    "timetable.bad_window": "the window ends after it starts, and lies between 0:00 and 30:00",
    "timetable.nothing_to_play": (
        "no trip of the window has a run to play; {count} trips were left out: choose a run for their line"
    ),
    "timetable.only_parts": (
        "no trip of the window serves its whole line; {count} trips were left out: only whole trips play"
    ),
    # T-310: the liveries
    "trainset.unknown": "the project holds no trainset with the id {id}",
    "trainset.unknown_livery": "there is no livery named {livery}; the liveries are {known}",
    # T-275: the place labels; the spec's own refusals are the design package's
    "place_label.unknown": "no place label has the id {id}",
    "place_label.unknown_design": "the label names the design {id}, which the variant does not hold",
    "place_label.station_outside": (
        "the station {station:.3f} m is outside the design, which runs from {start:.3f} m to {end:.3f} m"
    ),
    # T-236 A: a read connection may not make the backend run a program (`process_run`)
    "session.read_only_runs_program": (
        "this connection is read-only; '{method}' runs a program on the backend's machine"
    ),
    # T-250: Detect and an IFC file that holds alignments only (F208, F213)
    "import.ifc_alignments_only": (
        "{name} holds {count} IFC alignment(s) and no product, so it is not a model: "
        "use Import IFC alignments… to import them"
    ),
    # T-255: newer COYPU archives, the compute's choices and the archive's scenarios
    "coypu.runs_not_saved": (
        "the archive saved no run for {vehicles}, so they come without runs; compute them with Compute runs"
    ),
    "kinematics.not_certified": (
        "{vehicle} is certified below the cant deficiency of tier {tier}, so it has no run on that tier"
    ),
    "kinematics.own_profile": (
        "runs its own speed profile '{profile}' on every tier, so tier {tier} does not apply"
    ),
    "kinematics.no_published_speed": (
        "the tier TTP is the archive's published line speed, and this project keeps none: import a COYPU "
        "archive that carries it"
    ),
    "kinematics.bad_pattern": "pattern must be one of {patterns}, not '{pattern}'",
    "kinematics.bad_directions": (
        "directions must be 1 (forward), -1 (reverse) or both, once each, not {directions}"
    ),
    "coypu.scenarios.unknown_alignment": "no alignment has the id '{alignment_id}'",
    # T-256: the tolerances of `design.derive`
    "design.derive_tolerance": (
        "the derivation's {name} is {value:g}; it must be above 0 and at most {limit:g}"
    ),
    # T-261: the catalogue packs
    "pack.path_not_absolute": "the pack's path must be absolute, got '{path}'",
    "pack.no_file": "no such folder or file: '{name}'",
    "pack.not_a_pack": "'{name}' is neither a folder nor a ZIP",
    "pack.cannot_read": "cannot read '{name}': {reason}",
    "pack.unsafe_name": "the pack names a file outside itself: '{file}'",
    "pack.too_many_files": "the pack holds more than {limit} definitions",
    "pack.file_too_large": "the pack's file {file} holds more than {limit} bytes",
    "pack.too_large": "the pack's definitions hold more than {limit} bytes",
    "pack.empty": (
        "'{name}' holds no definitions: a pack keeps them in sections/, items/, assemblies/, layouts/ "
        "or rules/"
    ),
    "pack.invalid_file": "the pack's file {file} does not load, so nothing was imported: {reason}",
    "pack.duplicate": "the pack holds two different {kind} definitions named '{name}': {other} and {file}",
    "pack.conflict_unknown": "the pack has no conflict '{id}'",
    "pack.conflict_choice": "the conflict '{id}' is resolved by keep, replace or rename, not '{choice}'",
    "pack.conflict_unresolved": (
        "the project already holds '{id}' with another text: choose keep, replace or rename for each of the "
        "{count} conflicts"
    ),
    "pack.replace_breaks": (
        "replacing the definition of '{name}' breaks it, so nothing was imported: {reason}"
    ),
    "pack.too_many_rule_packs": "a project holds at most {limit} rule packs",
    "pack.activate_twice": "the pack holds two rule packs for the mode '{mode}': make one active by hand",
    # T-278: materials with textures
    "material.path_not_absolute": "the image's path must be absolute, got '{path}'",
    "material.no_file": "no such file or folder: '{name}'",
    "material.cannot_read": "cannot read '{name}': {reason}",
    "material.no_images": "{name} holds no PNG or JPEG image",
    "material.no_role": (
        "{name} holds images, but no name ends in _color, _normal or _roughness: choose one image instead"
    ),
    "material.two_for_role": (
        "{name} holds two {role} images, {first} and {second}: choose one, or keep each set in its own folder"
    ),
    "material.unknown": "the project holds no material '{sha256}'",
    "material.unknown_image": "no material of the project holds the image '{sha256}'",
    "material.image_part": "the image has {parts} part(s), counted from 0; there is no part {part}",
    "material.value": "the material is not valid: {reason}",
    "material.name_taken": "the project has another material named '{name}': choose another name",
    "material.too_many": "a project keeps at most {limit} materials",
    "material.surface_name": "'{name}' is not a material name: 1 to 64 characters in one line",
    "material.no_objects": "ids must not be empty",
    # T-263: a set's title block and unique sheet codes
    "sheet.code_taken": "the sheet code '{code}' is already used by another sheet of the variant",
    "sheet_set.title_block_code": "a sheet's code is its own: give it on the sheet, not in the set",
    "sheet_set.title_block_date": "the date of issue '{value}' is not an ISO date (YYYY-MM-DD)",
    # T-264: a gauge outline imported into a rule pack
    "gauge.path_not_absolute": "the outline's path must be absolute, got '{path}'",
    "gauge.no_file": "no such file: '{name}'",
    "gauge.unknown_pack": "no rule pack has the hash '{hash}'",
    "gauge.cannot_read": "cannot read '{name}': {reason}",
    "design.bad_name": "a design's name is one line of 1 to {limit} characters",
    # T-297: the refusals of what the user gave (`input_checks`)
    "crs.unknown": (
        "'{crs}' is not a coordinate reference system the app knows: give a code such as EPSG:5514, or "
        "search for the system by its name"
    ),
    "crs.not_metres": (
        "'{name}' ({crs}) does not give metres on a plane, and a project is measured in them: choose a "
        "projected system in metres, for example the national one or the UTM zone of the place"
    ),
    "import.other_crs": (
        "the file names {declared}, but its coordinates were read as {used}, the project's: if the track "
        "lies in the wrong place, start a new project from this file"
    ),
    "file.is_folder": "'{name}' is a folder: choose a file in it",
    "file.not_found": "no such file: {path}",
    "file.empty": "'{name}' is empty: save or export it again from the program that made it",
    "landxml.not_xml": (
        "'{name}' is not a whole XML file: it breaks off or is damaged at line {line}, column {column}. "
        "Export it again from the program that made it"
    ),
    "project.file_read_only": (
        "'{name}' is marked read-only, so it was not saved: save under another name, or clear the mark in "
        "the file's properties"
    ),
    # T-299: the first hour, from an empty window to a running train
    "project.none_open": "No project is open. Make a new project or open one first.",
    # T-326: the recovery copies of unsaved work
    "recovery.gone": "The kept changes are no longer there.",
    "recovery.app_only": "Only the app itself may use its recovery copies or close its project.",
    "recovery.not_deleted": "The kept changes could not be deleted: another program holds them.",
    "recovery.file_changed": (
        "'{name}' was opened with its kept changes, but its file has changed since. "
        "Save it under another name to keep both."
    ),
    "recovery.file_missing": (
        "'{name}' was opened with its kept changes, but its file cannot be found where it was. "
        "Save it to choose a place."
    ),
    "recovery.file_locked": (
        "'{name}' was opened with its kept changes, but its file cannot be written now: "
        "it is read-only or open elsewhere. "
        "Save it under another name."
    ),
    "project.another_open": "Another project was opened in the meantime, so nothing was changed.",
    "design.draw_points": "a drawing takes at most {limit} points, each with finite coordinates",
    "corridor.solids_range": (
        "no stretch of the corridor lies from {start} to {end}: it runs from {first} to {last}, and the end "
        "comes after the start"
    ),
    "corridor.no_sections": "{name} has no section yet. Add a section region to it, then build the corridor.",
    # T-314: the point clouds
    "pointcloud.unknown": "the project has no point cloud '{cloud}'",
    "pointcloud.no_file": (
        "'{name}' cannot be shown on this computer: its file is not here, or it is not the file that was "
        "imported"
    ),
    "pointcloud.file_unread": "'{name}' cannot be shown on this computer: its file cannot be read ({reason})",
    "pointcloud.other_tiles": "the point cloud's display tiles have changed; list them again",
    "pointcloud.no_tile": "there is no display tile {tile}; the cloud has {tiles}",
    "pointcloud.bad_value": "{name} must be above 0 and at most {limit:g}",
    "pointcloud.not_finite_value": "{name} must be made of finite numbers, not all of them 0",
    # T-319: the photogrammetric meshes
    "realitymesh.unknown": "the project has no photogrammetric mesh '{mesh}'",
    "realitymesh.no_file": (
        "'{name}' cannot be shown on this computer: its files are not here, or they are not the ones that "
        "were imported"
    ),
    "realitymesh.file_unread": (
        "'{name}' cannot be shown on this computer: its files cannot be read ({reason})"
    ),
    "realitymesh.other_tiles": "the mesh's display tiles have changed; list them again",
    "realitymesh.no_tile": "there is no display tile {tile}; the mesh has {tiles}",
}


def refusal(code: ErrorCode, error: MessageError) -> ProtocolError:
    """The wire refusal of a keyed error: its code, its English and its key with the named values."""
    return ProtocolError(code, error.message, key=error.key, args=error.message_args)


def no_project() -> ProtocolError:
    """The refusal of every request that needs a project when none is open."""
    return refusal(ErrorCode.NO_PROJECT, keyed(MESSAGES, "project.none_open"))


def refusal_of(code: ErrorCode, exc: BaseException) -> ProtocolError:
    """The wire refusal of `exc`: keyed when it is a keyed error, otherwise its text with no key."""
    if isinstance(exc, MessageError):
        return refusal(code, exc)
    return ProtocolError(code, str(exc))
