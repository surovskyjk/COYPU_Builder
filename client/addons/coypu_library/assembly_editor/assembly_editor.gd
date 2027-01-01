class_name AssemblyEditor
extends Window
## The assembly editor (T-194): a window that builds an assembly (`coypu/assembly/1`) from the library's items and assemblies. On the
## left, the parts as a tree (each part under the part it attaches to) and the library's entries to drag in; in the middle, the
## assembly in its own 3D view (an orbit camera, each attach point as small axes, the chosen part highlighted) and its text; on the
## right, the chosen part's properties: its name, its turn about its attach axis and the parameters it passes down, or the assembly's
## own parameters when no part is chosen.
##
## The text is the assembly (contract item 2). Every structured edit is one `assembly.edit` that returns the new text, with untouched
## lines kept byte for byte; undo and redo step through the texts the editor held. `assembly.preview` draws a text: the instances with
## their mesh keys and transforms, and the attach frames, as the backend flattened them. The client never composes a transform
## (contract item 1): each MultiMesh buffer is the reply's rows, unchanged. Save to project sends the text in its canonical form
## (`assembly.format`) as one `catalogue.import`, which is one history entry; Save as file… writes the same text to a `.yaml` file.
##
## A refusal is the backend's: its key's sentence ([method refusal_text]) shows under the view, the text keeps its last good state, and
## a refusal with a line marks it in the Text tab.
##
## [member requester] is the test seam: `(method: String, params: Dictionary) -> IpcEnvelope`, a coroutine.
##
## Sources (T-268, ADR 0030): a parameter row shows where its value comes from, as the object Inspector does ([SourceText]): the source
## in its caption's tooltip, a small **typical** tag for a typical value and **overridden** where the value shown replaces the sourced
## one. A part's parameter takes its definition's source from the library (`ParameterDTO.source`), overridden when the assembly passes a
## value down; the assembly's own parameter takes the library's entry of the assembly's name, overridden when its text is another.

## Save to project imported the assembly: its SHA-256 and its name.
signal saved(sha256: String, assembly_name: String)
## A preview reply was drawn.
signal drawn()

## The text New assembly… opens: no parts yet, a placeholder name and attribution to replace in the Text tab.
const NEW_ASSEMBLY := "schema: coypu/assembly/1\nname: new_assembly\nparts: []\nlicence: CC0-1.0\nattribution: the author\n"
## The turn of one rotation step about the attach axis [°] (contract item 3), and with Shift.
const ROTATION_STEP_DEG := 15.0
const FINE_ROTATION_STEP_DEG := 5.0
const WINDOW_SIZE := Vector2i(1120, 640)
const SIDE_WIDTH_PX := 250
const GRID_WIDTH_PX := 290
const AXIS_LENGTH_M := 0.35
const MARKER_RADIUS_M := 0.09
const HIGHLIGHT_COLOUR := Color(1.0, 0.72, 0.18, 0.45)
const CANDIDATE_COLOUR := Color(0.25, 0.9, 1.0, 0.9)
const MARKER_COLOUR := Color(0.95, 0.95, 0.98, 0.55)
const BACKGROUND := Color(0.15, 0.16, 0.18)
## The direction an opened assembly is first seen from [rad].
const VIEW_YAW := 0.75
const VIEW_PITCH := 0.45
const KEY_DUPLICATE := "placement.duplicate_part"
const DRAG_TYPE := "assembly_entry"
## The tree's metadata of the assembly's own row.
const ASSEMBLY_ROW := ""

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = _backend_request

var _meshes: ObjectMeshes
var _catalogue: LibraryCatalogue
var _snap := AttachSnap.new()
# The assembly's text, as last drawn without a refusal, and the texts before it (undo) and after it (redo).
var _text := ""
var _undo: Array[String] = []
var _redo: Array[String] = []
var _saved_text := ""
var _busy := false
# The last preview drawn.
var _result := {}
var _rows := PackedFloat32Array()
var _point_rows := PackedFloat32Array()
var _instance_parts: Array[String] = []
var _instance_keys: Array[String] = []
var _selected := ASSEMBLY_ROW
var _candidate := {}
var _dragged := ""
# The preview loop: at most one preview in flight; the newest text waits for it.
var _seq := 0
var _drawn_seq := 0
var _wanted := ""
var _wanted_dirty := false
var _in_flight := 0
var _drop_started_usec := 0
var _last_drop_ms := -1.0
var _previews := 0
# The view.
var _orbit_yaw := VIEW_YAW
var _orbit_pitch := VIEW_PITCH
var _orbit_distance := 14.0
var _orbit_target := Vector3(0.0, 3.0, 0.0)
var _dragging_view := 0  # the mouse button that drags the view, or 0
var _press_at := Vector2.ZERO
var _moved := false
var _framed_parts := -1

var _root := VBoxContainer.new()
var _undo_button := Button.new()
var _redo_button := Button.new()
var _save_button := Button.new()
var _save_file_button := Button.new()
var _title := Label.new()
var _parts := Tree.new()
var _palette := Tree.new()
var _search := LineEdit.new()
var _tabs := TabContainer.new()
var _container := SubViewportContainer.new()
var _viewport := SubViewport.new()
var _camera := Camera3D.new()
var _world := Node3D.new()
var _instance_nodes := {}  # mesh key -> MultiMeshInstance3D
var _highlight_nodes := {}  # mesh key -> MultiMeshInstance3D
var _points := MultiMeshInstance3D.new()
var _markers := MultiMeshInstance3D.new()
var _candidate_marker := MeshInstance3D.new()
var _hint := Label.new()
var _text_view := AssemblyTextView.new()
var _grid_holder := VBoxContainer.new()
var _grid := VBoxContainer.new()
var _status := Label.new()
var _file_dialog: FileDialog
var _close_confirm := ConfirmationDialog.new()
var _highlight_material := StandardMaterial3D.new()


func _init(meshes: ObjectMeshes = null, catalogue: LibraryCatalogue = null) -> void:
	name = "AssemblyEditor"
	title = tr("Assembly editor")
	_meshes = meshes if meshes != null else ObjectMeshes.new(Callable(self, "_mesh_request"))
	_catalogue = catalogue if catalogue != null else LibraryCatalogue.new()
	size = WINDOW_SIZE
	min_size = Vector2i(900, 520)
	wrap_controls = false
	transient = true
	visible = false
	_build()
	close_requested.connect(_on_close_requested)
	_catalogue.changed.connect(_fill_palette)
	_fill_palette()


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## One rotation step [°]: 15°, or 5° with Shift (contract item 3).
static func rotation_step(fine: bool) -> float:
	return FINE_ROTATION_STEP_DEG if fine else ROTATION_STEP_DEG


## The rows of `rows` (12 floats each) grouped by `keys[i]`, in order: `{key: PackedFloat32Array}`. The numbers are copied, not changed.
static func rows_by_key(keys: Array, rows: PackedFloat32Array) -> Dictionary:
	var out := {}
	for index in mini(keys.size(), rows.size() / 12):
		var key := String(keys[index])
		var held: PackedFloat32Array = out.get(key, PackedFloat32Array())
		held.append_array(rows.slice(12 * index, 12 * index + 12))
		out[key] = held
	return out


## Whether an instance's part path `path` belongs to the part `part_name` (the part itself, or a part inside it when it is an
## assembly).
static func is_of_part(path: String, part_name: String) -> bool:
	return path == part_name or path.begins_with(part_name + ".")


## The sentence a refusal shows: the editor's template of its key with its arguments filled, else a sentence for its code, else the
## backend's own. Read by key and code, never by the English.
static func refusal_text(error: Dictionary) -> String:
	var key := String(error.get("key", "")) if error.get("key") is String else ""
	var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
	var template := template_of(key, args)
	if not template.is_empty():
		return Messages.fill(template, args)
	match String(error.get("code", "")):
		"E_NO_PROJECT":
			return TranslationServer.translate("Open or create a project first.")
		"E_READ_ONLY":
			return TranslationServer.translate("The project is open read-only, so the assembly cannot be saved into it.")
		"E_BUSY":
			return TranslationServer.translate("The calculation service is busy. Try again in a moment.")
		"E_TIMEOUT", "E_DISCONNECTED":
			return TranslationServer.translate("The calculation service did not answer. Wait for it to reconnect, then try again.")
	return Messages.of_error(error)


## The editor's template of a refusal key, with `{name}` for each argument; "" for a key it does not know.
static func template_of(key: String, args: Dictionary) -> String:
	match key:
		"placement.cycle":
			return TranslationServer.translate("The assembly would contain itself through the part {part}. An assembly cannot be a part of itself.")
		"placement.unknown_point":
			if args.has("point"):
				return TranslationServer.translate("{point} is not an attach point here. Drop the part on one of the points shown.")
			return TranslationServer.translate("That is not an attach point here. Drop the part on one of the points shown.")
		"placement.expression", "placement.parameter":
			return TranslationServer.translate("That value is refused: give a number with its unit, such as 8 m, or an expression of the assembly's parameters, such as mast_height + 0.5 m. The old value stays.")
		"placement.unknown_parameter":
			if args.has("owner"):
				return TranslationServer.translate("{owner} has no parameter {parameter}.")
			return TranslationServer.translate("{parameter} is not a parameter name: small letters, digits and _.")
		"placement.too_many_parts":
			return TranslationServer.translate("An assembly holds at most {limit} parts; this would make {count}.")
		"placement.too_deep":
			return TranslationServer.translate("Assemblies nest at most {limit} levels deep.")
		"placement.too_many_instances":
			return TranslationServer.translate("An assembly flattens to at most {limit} items.")
		"placement.too_large":
			return TranslationServer.translate("The text is {bytes} bytes; an assembly's text may have at most {limit}.")
		"placement.duplicate_part":
			return TranslationServer.translate("There is already a part named {part}. Choose another name.")
		"placement.unknown_part":
			return TranslationServer.translate("The assembly has no part named {part}.")
		"placement.part_in_use":
			return TranslationServer.translate("{by} is attached to {part}. Remove {by} first, or attach it elsewhere.")
		"placement.unknown_ref":
			return TranslationServer.translate("{ref} is not an item or an assembly of the library.")
		"placement.ambiguous_name":
			return TranslationServer.translate("More than one definition is named {name}. Edit the text to name it by its SHA-256.")
	return ""


# --- the state, for the app and the tests ------------------------------------------------------------------

func text() -> String:
	return _text


## The texts undo steps back through, the newest last.
func undo_texts() -> Array[String]:
	return _undo.duplicate()


func redo_texts() -> Array[String]:
	return _redo.duplicate()


## Whether the text differs from the one opened or last saved.
func is_modified() -> bool:
	return _text != _saved_text


func is_busy() -> bool:
	return _busy


## The last preview drawn (`assembly.preview`'s result).
func result() -> Dictionary:
	return _result


## The parts of the last preview drawn, as the tree shows them.
func parts() -> Array:
	return _result.get("parts", [])


func part(part_name: String) -> Dictionary:
	for found: Dictionary in parts():
		if String(found.get("name", "")) == part_name:
			return found
	return {}


func selected() -> String:
	return _selected


func snap() -> AttachSnap:
	return _snap


func candidate() -> Dictionary:
	return _candidate


func status_text() -> String:
	return _status.text


func text_view() -> AssemblyTextView:
	return _text_view


func parts_tree() -> Tree:
	return _parts


func palette() -> Tree:
	return _palette


func preview_viewport() -> SubViewport:
	return _viewport


func preview_container() -> SubViewportContainer:
	return _container


func preview_camera() -> Camera3D:
	return _camera


## The property grid's rows as they are now (rebuilt for each part chosen and each reply drawn).
func grid() -> VBoxContainer:
	return _grid


func tabs() -> TabContainer:
	return _tabs


func meshes() -> ObjectMeshes:
	return _meshes


## The rows the instances of `key` are drawn with, read back from their MultiMesh.
func buffer(key: String) -> PackedFloat32Array:
	var node: MultiMeshInstance3D = _instance_nodes.get(key)
	if node == null or not node.visible or node.multimesh.instance_count == 0:
		return PackedFloat32Array()
	return node.multimesh.buffer


func drawn_keys() -> Array:
	var out: Array = []
	for key: String in _instance_nodes:
		if not buffer(key).is_empty():
			out.append(key)
	return out


## The rows of the chosen part's highlight for `key`, read back from their MultiMesh.
func highlight_buffer(key: String) -> PackedFloat32Array:
	var node: MultiMeshInstance3D = _highlight_nodes.get(key)
	if node == null or not node.visible or node.multimesh.instance_count == 0:
		return PackedFloat32Array()
	return node.multimesh.buffer


## The attach points' axes, read back from their MultiMesh.
func point_buffer() -> PackedFloat32Array:
	return _points.multimesh.buffer if _points.multimesh.instance_count > 0 else PackedFloat32Array()


## The time from the last drop to its preview drawn [ms]; -1 before one.
func last_drop_ms() -> float:
	return _last_drop_ms


func previews_sent() -> int:
	return _previews


## The catalogue the palette lists (the library's).
func set_catalogue(catalogue: LibraryCatalogue) -> void:
	if _catalogue.changed.is_connected(_fill_palette):
		_catalogue.changed.disconnect(_fill_palette)
	_catalogue = catalogue
	_catalogue.changed.connect(_fill_palette)
	_fill_palette()


# --- opening, editing, saving ------------------------------------------------------------------------------

## Coroutine. Opens a new assembly: the template, no parts.
func open_new() -> void:
	await open_text(NEW_ASSEMBLY)


## Coroutine. Opens the text of an assembly (an entry's `text`, or a file's). The undo history starts empty.
func open_text(assembly_text: String) -> void:
	_text = assembly_text
	_saved_text = assembly_text
	_undo.clear()
	_redo.clear()
	_selected = ASSEMBLY_ROW
	_result = {}
	_framed_parts = -1
	_orbit_yaw = VIEW_YAW
	_orbit_pitch = VIEW_PITCH
	_set_status("")
	_text_view.show_text(assembly_text)
	_update_buttons()
	if not visible:
		popup_centered(WINDOW_SIZE)
	await preview_now()


## Coroutine. Sends one structured edit (`assembly.edit`'s op: `{kind, ...}`) and, when the backend takes it, makes its text the
## assembly's and draws it. A refusal leaves the text as it was and shows its sentence. Returns whether the edit was taken.
func edit(op: Dictionary) -> bool:
	if _busy:
		_set_status(tr("Wait for the last change to finish."))
		return false
	_busy = true
	var envelope: IpcEnvelope = await requester.call("assembly.edit", {"text": _text, "op": op})
	_busy = false
	if envelope == null or envelope.type != "res":
		_show_refusal(envelope.error if envelope != null else {}, false, _line_of_op(op))
		_rebuild_grid()
		return false
	var edited := String(envelope.result.get("text", _text))
	_commit(edited)
	await preview_now()
	return true


## Coroutine. Makes `typed` (the Text tab's) the assembly's text when its preview has no refusal; a refusal is marked at its line and
## the text stays as it was. Returns whether it was taken.
func apply_text(typed: String) -> bool:
	var envelope := await _preview_request(typed)
	if envelope == null or envelope.type != "res":
		_show_refusal(envelope.error if envelope != null else {}, true)
		return false
	if bool(envelope.result.get("superseded", false)):
		return false
	var refusal: Variant = envelope.result.get("refusal")
	if refusal is Dictionary:
		_show_refusal(refusal as Dictionary, true)
		return false
	_commit(typed)
	_draw(envelope)
	return true


func undo() -> void:
	if _undo.is_empty() or _busy:
		return
	_redo.append(_text)
	_text = _undo.pop_back()
	_after_history()


func redo() -> void:
	if _redo.is_empty() or _busy:
		return
	_undo.append(_text)
	_text = _redo.pop_back()
	_after_history()


## Coroutine. Save to project: the text in its canonical form as one `catalogue.import`. Returns the import's result, or {} when
## refused.
func save_to_project() -> Dictionary:
	var canonical := await _canonical()
	if canonical.is_empty():
		return {}
	var envelope: IpcEnvelope = await requester.call("catalogue.import", {"text": canonical})
	if envelope == null or envelope.type != "res":
		_show_refusal(envelope.error if envelope != null else {})
		return {}
	if canonical != _text:
		_commit(canonical)
		_draw_later()
	_saved_text = _text
	_update_buttons()
	var assembly_name := String(envelope.result.get("name", ""))
	_set_status(tr("Saved to the project as {name}.").format({"name": assembly_name}))
	saved.emit(String(envelope.result.get("sha256", "")), assembly_name)
	return envelope.result


## Coroutine. Save as file…: the text in its canonical form, written to `path` (LF, UTF-8). Returns whether it was written.
func save_to_file(path: String) -> bool:
	var canonical := await _canonical()
	if canonical.is_empty():
		return false
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		_set_status(tr("The file could not be written: {reason}.").format({"reason": error_string(FileAccess.get_open_error())}))
		return false
	file.store_string(canonical)
	file.close()
	_set_status(tr("Saved as {file}.").format({"file": path.get_file()}))
	return true


func _canonical() -> String:
	var envelope: IpcEnvelope = await requester.call("assembly.format", {"text": _text})
	if envelope == null or envelope.type != "res":
		_show_refusal(envelope.error if envelope != null else {})
		return ""
	return String(envelope.result.get("text", ""))


func _commit(new_text: String) -> void:
	if new_text == _text:
		return
	_undo.append(_text)
	_redo.clear()
	_text = new_text
	_text_view.show_text(_text)
	_set_status("")
	_update_buttons()


func _after_history() -> void:
	_text_view.show_text(_text)
	_set_status("")
	_update_buttons()
	_draw_later()


func _draw_later() -> void:
	_wanted = _text
	_wanted_dirty = true
	_pump()


# --- the parts: drops, rotation, parameters, names ---------------------------------------------------------

## Coroutine. Drops the library entry `sha256` where the ray from `origin` along `direction` points: with no parts yet it becomes the
## root; otherwise it attaches by its own point ([method AttachSnap.own_point]) to the attach point nearest the ray, when the ray
## passes within [constant AttachSnap.RADIUS_M] of it. Beyond that nothing is added. Returns whether a part was added.
func drop(sha256: String, origin: Vector3, direction: Vector3) -> bool:
	_clear_candidate()
	var entry := _catalogue.entry(sha256)
	if entry.is_empty():
		return false
	var op := {"kind": "add_part", "ref": String(entry.get("name", ""))}
	if not parts().is_empty():
		var hit := _snap.nearest_to_ray(origin, direction.normalized())
		if hit.is_empty():
			_set_status(tr("Drop the part on an attach point: within {radius} of one of the points shown.").format(
				{"radius": Fmt.length_m(AttachSnap.RADIUS_M, 1)}))
			return false
		var own := AttachSnap.own_point(entry)
		if own.is_empty():
			_set_status(tr("{name} has no attach point, so it cannot be attached.").format({"name": String(entry.get("name", ""))}))
			return false
		op["parent"] = String(hit["part"])
		op["parent_point"] = String(hit["point"])
		op["own_point"] = own
	_drop_started_usec = Time.get_ticks_usec()
	var taken := await edit(op)
	if taken:
		_last_drop_ms = float(Time.get_ticks_usec() - _drop_started_usec) / 1000.0
	return taken


## Coroutine. [method drop] at the point `at` of the preview (its pixels).
func drop_at(sha256: String, at: Vector2) -> bool:
	return await drop(sha256, _camera.project_ray_origin(at), _camera.project_ray_normal(at))


## The candidate a drag of `sha256` at `at` (the preview's pixels) would attach to, highlighted; {} beyond the radius.
func hover_at(sha256: String, at: Vector2) -> Dictionary:
	_dragged = sha256
	_candidate = _snap.nearest_to_ray(_camera.project_ray_origin(at), _camera.project_ray_normal(at))
	_show_candidate()
	return _candidate


## Coroutine. Turns the chosen part by one step about its attach axis: `direction` +1 or -1, 5° with `fine` (Shift), else 15°.
func rotate_selected(direction: int, fine: bool = false) -> bool:
	var chosen := part(_selected)
	if chosen.is_empty():
		return false
	var about := float(chosen.get("rotation_deg", 0.0)) + float(signi(direction)) * rotation_step(fine)
	return await edit({"kind": "set_rotation", "name": _selected, "about_deg": about})


## Coroutine. Sets the turn of the chosen part [°].
func set_rotation(part_name: String, about_deg: float) -> bool:
	return await edit({"kind": "set_rotation", "name": part_name, "about_deg": about_deg})


## Coroutine. Sets a parameter the part `part_name` passes down (`""`: the assembly's own); an empty value removes it.
func set_parameter(part_name: String, key: String, value: String) -> bool:
	return await edit({"kind": "set_parameter", "name": part_name, "key": key, "value": value})


func rename_part(part_name: String, to: String) -> bool:
	var was_chosen := _selected == part_name
	var taken := await edit({"kind": "rename", "name": part_name, "to": to})
	if taken and was_chosen:
		select_part(to)
	return taken


func remove_part(part_name: String) -> bool:
	var taken := await edit({"kind": "remove_part", "name": part_name})
	if taken and _selected == part_name:
		select_part(ASSEMBLY_ROW)
	return taken


## Chooses a part: the tree, the highlight and the grid follow. `""` chooses the assembly itself.
func select_part(part_name: String) -> void:
	_selected = part_name if not part(part_name).is_empty() else ASSEMBLY_ROW
	_select_row()
	_show_highlight()
	_rebuild_grid()


# --- the preview ------------------------------------------------------------------------------------------

## Coroutine. Previews the current text now and draws the reply.
func preview_now() -> void:
	var envelope := await _preview_request(_text)
	if envelope != null and envelope.type == "res" and not bool(envelope.result.get("superseded", false)):
		if envelope.result.get("refusal") is Dictionary:
			_show_refusal(envelope.result["refusal"] as Dictionary, false, 0, true)
		_draw(envelope)


func _preview_request(assembly_text: String) -> IpcEnvelope:
	_seq = Backend.next_preview_seq()
	var seq := _seq
	_previews += 1
	_in_flight += 1
	var envelope: IpcEnvelope = await requester.call("assembly.preview", {"text": assembly_text, "seq": seq})
	_in_flight -= 1
	if seq < _drawn_seq:
		return null
	_drawn_seq = seq
	return envelope


func _pump() -> void:
	if _in_flight > 0 or not _wanted_dirty:
		return
	_wanted_dirty = false
	var wanted := _wanted
	var envelope := await _preview_request(wanted)
	if envelope != null and envelope.type == "res" and not bool(envelope.result.get("superseded", false)) and wanted == _text:
		_draw(envelope)
	_pump()


## Draws a preview reply: each mesh key's rows as the buffer of its MultiMesh, exactly as sent, and each attach point's frame.
func _draw(envelope: IpcEnvelope) -> void:
	_result = envelope.result
	_rows = envelope.blobs.get("transforms", PackedFloat32Array())
	_point_rows = envelope.blobs.get("points", PackedFloat32Array())
	_instance_parts.clear()
	_instance_keys.clear()
	for instance: Dictionary in _result.get("instances", []):
		_instance_parts.append(String(instance.get("part", "")))
		_instance_keys.append(String(instance.get("mesh_key", "")))
	var by_key := rows_by_key(_instance_keys, _rows)
	for key: String in _instance_nodes:
		if not by_key.has(key):
			_set_rows(_instance_nodes[key] as MultiMeshInstance3D, PackedFloat32Array())
	for key: String in by_key:
		_set_rows(_instance_node(key), by_key[key])
	_set_rows(_points, _point_rows)
	_set_rows(_markers, _point_rows)
	_markers.visible = not _dragged.is_empty()
	_snap.set_frames(_result.get("points", []), _point_rows)
	if part(_selected).is_empty():
		_selected = ASSEMBLY_ROW
	DataText.show(_title, String(_result.get("name", "")))
	_fill_parts()
	_show_highlight()
	_rebuild_grid()
	_frame_view_on_new_parts()
	drawn.emit()


func _set_rows(node: MultiMeshInstance3D, rows: PackedFloat32Array) -> void:
	node.multimesh.instance_count = rows.size() / 12
	if not rows.is_empty():
		node.multimesh.buffer = rows
	node.visible = not rows.is_empty()


func _instance_node(key: String) -> MultiMeshInstance3D:
	if _instance_nodes.has(key):
		return _instance_nodes[key]
	var node := MultiMeshInstance3D.new()
	node.name = "Instances_%d" % _instance_nodes.size()
	node.multimesh = _multimesh(_meshes.cached(key))
	_world.add_child(node)
	_instance_nodes[key] = node
	var highlight := MultiMeshInstance3D.new()
	highlight.name = "Highlight_%d" % _highlight_nodes.size()
	highlight.multimesh = _multimesh(_meshes.cached(key))
	highlight.material_override = _highlight_material
	highlight.visible = false
	_world.add_child(highlight)
	_highlight_nodes[key] = highlight
	if not _meshes.has_mesh(key):
		_fetch_mesh(key)
	return node


func _fetch_mesh(key: String) -> void:
	var mesh := await _meshes.mesh(key)
	if mesh == null or not is_instance_valid(self):
		return
	(_instance_nodes[key] as MultiMeshInstance3D).multimesh.mesh = mesh
	(_highlight_nodes[key] as MultiMeshInstance3D).multimesh.mesh = mesh


static func _multimesh(mesh: Mesh) -> MultiMesh:
	var multimesh := MultiMesh.new()
	multimesh.transform_format = MultiMesh.TRANSFORM_3D
	multimesh.mesh = mesh
	return multimesh


func _show_highlight() -> void:
	var chosen := {}
	if _selected != ASSEMBLY_ROW:
		for index in _instance_parts.size():
			if is_of_part(_instance_parts[index], _selected):
				var held: PackedFloat32Array = chosen.get(_instance_keys[index], PackedFloat32Array())
				held.append_array(_rows.slice(12 * index, 12 * index + 12))
				chosen[_instance_keys[index]] = held
	for key: String in _highlight_nodes:
		_set_rows(_highlight_nodes[key] as MultiMeshInstance3D, chosen.get(key, PackedFloat32Array()))


func _show_candidate() -> void:
	_markers.visible = not _dragged.is_empty() and _point_rows.size() > 0
	var position: Variant = _snap.position_of(String(_candidate.get("name", ""))) if not _candidate.is_empty() else null
	_candidate_marker.visible = position != null
	if position != null:
		_candidate_marker.position = position
		var entry := _catalogue.entry(_dragged)
		_hint.text = tr("Attach by {own} to {point}").format({"own": AttachSnap.own_point(entry), "point": String(_candidate["name"])})
	elif not _dragged.is_empty():
		_hint.text = tr("Drop on a highlighted attach point") if not parts().is_empty() else tr("Drop to make it the first part")
	else:
		_hint.text = ""
	_hint.visible = not _hint.text.is_empty()


func _clear_candidate() -> void:
	_dragged = ""
	_candidate = {}
	_show_candidate()


## The camera frames the assembly when its parts come or go (a drop, a removal, an undo of one, a text opened), keeping the
## direction it looks from; a turn or a parameter does not move it. The bounds are the instances' boxes and the attach points: a view,
## not geometry.
func _frame_view_on_new_parts() -> void:
	var count := parts().size()
	if count == _framed_parts:
		return
	_framed_parts = count
	var bounds := AABB()
	var first := true
	for index in _rows.size() / 12:
		var mesh := _meshes.cached(_instance_keys[index]) if index < _instance_keys.size() else null
		var box := AABB(Vector3.ZERO, Vector3.ZERO) if mesh == null else mesh.get_aabb()
		box = ObjectMeshes.transform_of(_rows, index) * box
		bounds = box if first else bounds.merge(box)
		first = false
	for index in _point_rows.size() / 12:
		var at := Vector3(_point_rows[12 * index + 3], _point_rows[12 * index + 7], _point_rows[12 * index + 11])
		bounds = AABB(at, Vector3.ZERO) if first else bounds.expand(at)
		first = false
	if first:
		_orbit_target = Vector3(0.0, 1.0, 0.0)
		_orbit_distance = 8.0
	else:
		var radius := maxf(bounds.size.length() * 0.5, 1.0)
		_orbit_target = bounds.get_center()
		_orbit_distance = clampf(radius * 1.15 / sin(deg_to_rad(_camera.fov * 0.5)), 4.0, 400.0)
	_place_camera()


## The point the view turns about.
func orbit_target() -> Vector3:
	return _orbit_target


## Turns the view about its target by `yaw` and `pitch` [rad] (the orbit a left drag makes).
func orbit(yaw: float, pitch: float) -> void:
	_orbit_yaw = wrapf(_orbit_yaw + yaw, -PI, PI)
	_orbit_pitch = clampf(_orbit_pitch + pitch, -1.45, 1.45)
	_place_camera()


func zoom(factor: float) -> void:
	_orbit_distance = clampf(_orbit_distance * factor, 0.5, 500.0)
	_place_camera()


func _place_camera() -> void:
	var offset := Vector3(cos(_orbit_pitch) * sin(_orbit_yaw), sin(_orbit_pitch), cos(_orbit_pitch) * cos(_orbit_yaw)) * _orbit_distance
	_camera.look_at_from_position(_orbit_target + offset, _orbit_target, Vector3.UP)
	_camera.near = maxf(_orbit_distance * 0.01, 0.02)
	_camera.far = _orbit_distance * 20.0 + 50.0


func _pan(delta: Vector2) -> void:
	var scale := _orbit_distance * 0.0015
	_orbit_target += (-_camera.global_basis.x * delta.x + _camera.global_basis.y * delta.y) * scale
	_place_camera()


## The part whose instance is under the point `at` of the preview (its pixels), or "".
func part_at(at: Vector2) -> String:
	var origin := _camera.project_ray_origin(at)
	var direction := _camera.project_ray_normal(at)
	var best := ""
	var best_distance := INF
	for index in _instance_keys.size():
		var mesh := _meshes.cached(_instance_keys[index])
		if mesh == null:
			continue
		var inverse := ObjectMeshes.transform_of(_rows, index).affine_inverse()
		var hit: Variant = mesh.get_aabb().intersects_ray(inverse * origin, inverse.basis * direction)
		if hit != null:
			var distance := origin.distance_to(ObjectMeshes.transform_of(_rows, index) * (hit as Vector3))
			if distance < best_distance:
				best_distance = distance
				best = _instance_parts[index].get_slice(".", 0)
	return best


# --- the window's controls ---------------------------------------------------------------------------------

func _build() -> void:
	var panel := PanelContainer.new()
	panel.name = "Background"
	panel.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(panel)
	var margin := MarginContainer.new()
	for side: String in ["margin_left", "margin_right", "margin_top", "margin_bottom"]:
		margin.add_theme_constant_override(side, 8)
	panel.add_child(margin)
	_root.name = "Root"
	margin.add_child(_root)
	_build_toolbar()
	var split := HBoxContainer.new()
	split.name = "Body"
	split.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_root.add_child(split)
	split.add_child(_build_side())
	split.add_child(_build_centre())
	split.add_child(_build_grid())
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status.theme_type_variation = &"ErrorLabel"
	_status.visible = false
	_root.add_child(_status)
	_file_dialog = FileDialog.new()
	_file_dialog.name = "SaveFileDialog"
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.use_native_dialog = true
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.title = tr("Save the assembly as a file")
	_file_dialog.filters = PackedStringArray(["*.yaml ; " + tr("Assembly (YAML)")])
	_file_dialog.file_selected.connect(func(path: String) -> void: save_to_file(path))
	add_child(_file_dialog)
	_close_confirm.name = "CloseConfirm"
	_close_confirm.title = tr("Close the assembly editor")
	_close_confirm.dialog_text = tr("The assembly has changes that are not saved. Close it anyway?")
	_close_confirm.ok_button_text = tr("Close without saving")
	_close_confirm.confirmed.connect(hide)
	add_child(_close_confirm)
	_highlight_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_highlight_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_highlight_material.albedo_color = HIGHLIGHT_COLOUR
	_highlight_material.no_depth_test = true
	_highlight_material.render_priority = 10
	_update_buttons()


func _build_toolbar() -> void:
	var bar := HBoxContainer.new()
	bar.name = "Toolbar"
	_root.add_child(bar)
	_undo_button.name = "Undo"
	_undo_button.text = tr("Undo")
	_undo_button.tooltip_text = tr("Step back to the assembly's text before the last change (Ctrl+Z).")
	_undo_button.shortcut = _shortcut(KEY_Z, false)
	_undo_button.pressed.connect(undo)
	bar.add_child(_undo_button)
	_redo_button.name = "Redo"
	_redo_button.text = tr("Redo")
	_redo_button.tooltip_text = tr("Make the change undone last again (Ctrl+Y).")
	_redo_button.shortcut = _shortcut(KEY_Y, false)
	_redo_button.pressed.connect(redo)
	bar.add_child(_redo_button)
	_title.name = "AssemblyName"
	_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	bar.add_child(_title)
	_save_file_button.name = "SaveAsFile"
	_save_file_button.text = tr("Save as file…")
	_save_file_button.tooltip_text = tr("Write the assembly's text to a .yaml file, to share it or keep it outside the project.")
	_save_file_button.pressed.connect(func() -> void:
		_file_dialog.current_file = String(_result.get("name", "assembly")) + ".yaml"
		_file_dialog.popup_centered_ratio(0.6))
	bar.add_child(_save_file_button)
	_save_button.name = "SaveToProject"
	_save_button.text = tr("Save to project")
	_save_button.tooltip_text = tr("Add the assembly to the project's library in its canonical form. One step of the project's undo.")
	_save_button.shortcut = _shortcut(KEY_S, false)
	_save_button.pressed.connect(func() -> void: save_to_project())
	bar.add_child(_save_button)


static func _shortcut(keycode: Key, shift: bool) -> Shortcut:
	var key := InputEventKey.new()
	key.keycode = keycode
	key.ctrl_pressed = true
	key.shift_pressed = shift
	var shortcut := Shortcut.new()
	shortcut.events = [key]
	return shortcut


func _build_side() -> Control:
	var side := VSplitContainer.new()
	side.name = "Side"
	side.custom_minimum_size = Vector2(SIDE_WIDTH_PX, 0.0)
	var top := VBoxContainer.new()
	top.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var parts_label := Label.new()
	parts_label.text = tr("Parts")
	top.add_child(parts_label)
	_parts.name = "Parts"
	_parts.columns = 2
	_parts.hide_root = false
	_parts.select_mode = Tree.SELECT_ROW
	_parts.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_parts.set_column_expand(0, true)
	_parts.set_column_expand(1, true)
	_parts.tooltip_text = tr("Each part under the part it attaches to. Choose one to see its properties; Delete removes it.")
	_parts.item_selected.connect(func() -> void:
		var row := _parts.get_selected()
		if row != null:
			select_part(String(row.get_metadata(0))))
	_parts.gui_input.connect(_on_parts_input)
	top.add_child(_parts)
	side.add_child(top)
	var bottom := VBoxContainer.new()
	bottom.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var library_label := Label.new()
	library_label.text = tr("Library: drag onto a point")
	bottom.add_child(library_label)
	_search.name = "Search"
	_search.placeholder_text = tr("Search the library")
	_search.clear_button_enabled = true
	_search.text_changed.connect(func(_text: String) -> void: _fill_palette())
	bottom.add_child(_search)
	_palette.name = "Palette"
	_palette.hide_root = true
	_palette.select_mode = Tree.SELECT_ROW
	_palette.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_palette.tooltip_text = tr("Drag an item or an assembly onto an attach point in the view. The first part needs no point.")
	_palette.set_drag_forwarding(_palette_drag_data, Callable(), Callable())
	bottom.add_child(_palette)
	side.add_child(bottom)
	return side


func _build_centre() -> Control:
	_tabs.name = "Views"
	_tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var view := Control.new()
	view.name = "Preview"
	_container.name = "PreviewContainer"
	_container.stretch = true
	_container.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_container.mouse_filter = Control.MOUSE_FILTER_STOP
	_container.gui_input.connect(_on_view_input)
	_container.set_drag_forwarding(Callable(), _can_drop_entry, _drop_entry)
	view.add_child(_container)
	_viewport.name = "PreviewViewport"
	_viewport.own_world_3d = true
	_viewport.msaa_3d = Viewport.MSAA_2X
	_container.add_child(_viewport)
	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = BACKGROUND
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color(0.6, 0.6, 0.65)
	var world_environment := WorldEnvironment.new()
	world_environment.environment = environment
	_viewport.add_child(world_environment)
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-50.0, 35.0, 0.0)
	_viewport.add_child(light)
	_world.name = "Assembly"
	_viewport.add_child(_world)
	_camera.name = "OrbitCamera"
	_camera.fov = 40.0
	_camera.current = true
	_viewport.add_child(_camera)
	_place_camera()
	_world.add_child(_ground_grid())
	_points.name = "AttachPoints"
	_points.multimesh = _multimesh(_axes_mesh())
	_world.add_child(_points)
	_markers.name = "Candidates"
	var marker_mesh := SphereMesh.new()
	marker_mesh.radius = MARKER_RADIUS_M
	marker_mesh.height = 2.0 * MARKER_RADIUS_M
	marker_mesh.material = _flat_material(MARKER_COLOUR)
	_markers.multimesh = _multimesh(marker_mesh)
	_markers.visible = false
	_world.add_child(_markers)
	_candidate_marker.name = "Candidate"
	var candidate_mesh := SphereMesh.new()
	candidate_mesh.radius = MARKER_RADIUS_M * 1.8
	candidate_mesh.height = 3.6 * MARKER_RADIUS_M
	candidate_mesh.material = _flat_material(CANDIDATE_COLOUR)
	_candidate_marker.mesh = candidate_mesh
	_candidate_marker.visible = false
	_world.add_child(_candidate_marker)
	_hint.name = "Hint"
	_hint.position = Vector2(10.0, 8.0)
	_hint.add_theme_color_override(&"font_color", Color(0.85, 0.95, 1.0))
	_hint.add_theme_color_override(&"font_outline_color", Color(0.0, 0.0, 0.0))
	_hint.add_theme_constant_override(&"outline_size", 4)
	_hint.visible = false
	view.add_child(_hint)
	_tabs.add_child(view)
	_tabs.set_tab_title(0, tr("Preview"))
	_text_view.applied.connect(func(typed: String) -> void: apply_text(typed))
	_tabs.add_child(_text_view)
	_tabs.set_tab_title(1, tr("Text"))
	return _tabs


func _build_grid() -> Control:
	var scroll := ScrollContainer.new()
	scroll.name = "Properties"
	scroll.custom_minimum_size = Vector2(GRID_WIDTH_PX, 0.0)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_grid_holder.name = "Grid"
	_grid_holder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_grid_holder)
	_grid.name = "Rows"
	_grid_holder.add_child(_grid)
	return scroll


static func _flat_material(colour: Color) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = colour
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA if colour.a < 1.0 else BaseMaterial3D.TRANSPARENCY_DISABLED
	material.no_depth_test = true
	material.render_priority = 20
	return material


## Three short lines, x red, y green, z blue: an attach point's frame, drawn by the point's row.
static func _axes_mesh() -> ArrayMesh:
	var vertices := PackedVector3Array()
	var colours := PackedColorArray()
	for axis: Array in [[Vector3.RIGHT, Color(0.95, 0.3, 0.3)], [Vector3.UP, Color(0.35, 0.9, 0.35)], [Vector3.BACK, Color(0.35, 0.55, 1.0)]]:
		vertices.append(Vector3.ZERO)
		vertices.append((axis[0] as Vector3) * AXIS_LENGTH_M)
		colours.append(axis[1])
		colours.append(axis[1])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_COLOR] = colours
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.vertex_color_use_as_albedo = true
	material.no_depth_test = true
	material.render_priority = 21
	mesh.surface_set_material(0, material)
	return mesh


## A 1 m grid on the assembly's ground plane, 20 m across: where its origin is.
static func _ground_grid() -> MeshInstance3D:
	var vertices := PackedVector3Array()
	for step in range(-10, 11):
		vertices.append(Vector3(float(step), 0.0, -10.0))
		vertices.append(Vector3(float(step), 0.0, 10.0))
		vertices.append(Vector3(-10.0, 0.0, float(step)))
		vertices.append(Vector3(10.0, 0.0, float(step)))
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = Color(0.4, 0.42, 0.46)
	mesh.surface_set_material(0, material)
	var node := MeshInstance3D.new()
	node.name = "Ground"
	node.mesh = mesh
	return node


func _fill_parts() -> void:
	_parts.clear()
	var root := _parts.create_item()
	DataText.set_cell(root, 0, String(_result.get("name", tr("Assembly"))))
	root.set_text(1, tr("assembly"))
	root.set_metadata(0, ASSEMBLY_ROW)
	var rows := {ASSEMBLY_ROW: root}
	for found: Dictionary in parts():
		var parent: TreeItem = rows.get(String(found.get("parent", "")), root)
		var row := _parts.create_item(parent)
		var part_name := String(found.get("name", ""))
		DataText.set_cell(row, 0, part_name)
		row.set_text(1, String(found.get("ref", "")))
		row.set_metadata(0, part_name)
		var where := tr("the assembly's root") if String(found.get("parent", "")).is_empty() else \
			tr("at {point} by {own}").format({"point": String(found["parent"]) + "." + String(found.get("parent_point", "")), "own": String(found.get("own_point", ""))})
		row.set_tooltip_text(0, where)
		row.set_tooltip_text(1, where)
		rows[part_name] = row
	_select_row()


func _select_row() -> void:
	var row := _parts.get_root()
	var stack: Array = [row] if row != null else []
	while not stack.is_empty():
		var item: TreeItem = stack.pop_back()
		if String(item.get_metadata(0)) == _selected:
			if _parts.get_selected() != item:
				_parts.set_selected(item, 0)
			return
		stack.append_array(item.get_children())


func _fill_palette() -> void:
	if _palette == null:
		return
	_palette.clear()
	var root := _palette.create_item()
	var words := _search.text.to_lower().split(" ", false)
	for entry: Dictionary in _catalogue.entries():
		var entry_name := String(entry.get("name", ""))
		var searched := LibraryCatalogue.folded(entry_name + " " + ItemTitle.search_words(entry))
		var matched := true
		for word in words:
			if not searched.contains(LibraryCatalogue.folded(word)):
				matched = false
		if not matched:
			continue
		var row := _palette.create_item(root)
		row.set_text(0, ItemTitle.of_entry(entry))
		row.set_metadata(0, String(entry.get("sha256", "")))
		var points: Array = entry.get("attach_points", [])
		row.set_tooltip_text(0, tr("Attaches by {own}; points: {points}").format({"own": AttachSnap.own_point(entry), "points": ", ".join(PackedStringArray(points))}) \
			if not points.is_empty() else tr("No attach point: it can only be the first part."))


func _rebuild_grid() -> void:
	# The old rows are freed at the end of the frame, and leave at once: a field whose signal is running may be among them.
	_grid.name = "Old_%d" % _grid.get_instance_id()
	_grid.visible = false
	_grid.queue_free()
	_grid = VBoxContainer.new()
	_grid.name = "Rows"
	_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_grid_holder.add_child(_grid)
	if _selected == ASSEMBLY_ROW:
		_assembly_grid()
	else:
		_part_grid(part(_selected))


func _heading(text_shown: String) -> void:
	var label := Label.new()
	label.text = text_shown
	label.theme_type_variation = &"HeaderSmall"
	_grid.add_child(label)


func _row(caption: String, field: Control, tip: String = "", source: Variant = null, overridden: bool = false) -> void:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.name = "Caption"
	label.text = caption
	label.custom_minimum_size = Vector2(96.0, 0.0)
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.tooltip_text = tip
	row.add_child(label)
	var sourced: Dictionary = source if source is Dictionary else {}
	if not sourced.is_empty():
		# T-268: the source in the caption's tooltip, and the tags the object Inspector shows
		var lines := PackedStringArray([caption, SourceText.tooltip(sourced, overridden)])
		if not tip.is_empty():
			lines.append(tip)
		label.tooltip_text = "\n".join(lines)
		label.mouse_filter = Control.MOUSE_FILTER_PASS
		if bool(sourced.get("typical", false)):
			row.add_child(SourceText.tag("Typical", tr("typical"), label.tooltip_text))
		if overridden:
			row.add_child(SourceText.tag("Overridden", tr("overridden"), label.tooltip_text))
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	_grid.add_child(row)


## The library's parameter `parameter_name` of the assembly's own entry (the one of its name), or empty.
func _own_declared(parameter_name: String) -> Dictionary:
	var entry: Dictionary = _catalogue.entry_named(String(_result.get("name", ""))) if _catalogue != null else {}
	for parameter: Variant in entry.get("parameters", []):
		if parameter is Dictionary and String((parameter as Dictionary).get("name", "")) == parameter_name:
			return parameter
	return {}


func _assembly_grid() -> void:
	_heading(tr("Assembly"))
	var note := Label.new()
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.text = tr("The name, the description, the licence and the attribution are edited in the Text tab.")
	_grid.add_child(note)
	_heading(tr("Parameters"))
	for value: Dictionary in _result.get("parameters", []):
		var key := String(value.get("name", ""))
		var field := LineEdit.new()
		field.name = "Parameter_" + key
		field.text = String(value.get("text", ""))
		field.tooltip_text = tr("A value with its unit, such as 8 m. Empty removes the parameter.")
		field.text_submitted.connect(func(typed: String) -> void: set_parameter(ASSEMBLY_ROW, key, typed))
		var declared := _own_declared(key)
		_row(key, field, "", declared.get("source"), not declared.is_empty() and String(declared.get("text", "")) != field.text)
	var add_row := HBoxContainer.new()
	var new_name := LineEdit.new()
	new_name.name = "NewParameterName"
	new_name.placeholder_text = tr("name")
	new_name.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var new_value := LineEdit.new()
	new_value.name = "NewParameterValue"
	new_value.placeholder_text = tr("value")
	new_value.tooltip_text = tr("A value with its unit, such as 8 m.")
	new_value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var add := Button.new()
	add.name = "AddParameter"
	add.text = tr("Add")
	add.tooltip_text = tr("Add a parameter of the assembly, which its parts can pass down by its name.")
	add.pressed.connect(func() -> void: set_parameter(ASSEMBLY_ROW, new_name.text.strip_edges(), new_value.text.strip_edges()))
	add_row.add_child(new_name)
	add_row.add_child(new_value)
	add_row.add_child(add)
	_grid.add_child(add_row)


func _part_grid(chosen: Dictionary) -> void:
	var part_name := String(chosen.get("name", ""))
	_heading(tr("Part"))
	var name_field := LineEdit.new()
	name_field.name = "PartName"
	name_field.text = part_name
	name_field.tooltip_text = tr("The part's name: small letters, digits and _. Enter renames it.")
	name_field.text_submitted.connect(func(typed: String) -> void: rename_part(part_name, typed.strip_edges()))
	_row(tr("Name"), name_field)
	var ref := Label.new()
	ref.text = String(chosen.get("ref", ""))
	ref.clip_text = true
	_row(tr("Definition"), ref)
	var where := Label.new()
	where.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var is_root := String(chosen.get("parent", "")).is_empty()
	where.text = tr("the assembly's root") if is_root else \
		tr("{point} by {own}").format({"point": String(chosen["parent"]) + "." + String(chosen.get("parent_point", "")), "own": String(chosen.get("own_point", ""))})
	_row(tr("Attached"), where)
	if not is_root:
		var turn := HBoxContainer.new()
		var left := Button.new()
		left.name = "TurnLeft"
		left.text = "↺"
		left.tooltip_text = tr("Turn the part 15° about its attach axis; with Shift, 5°.")
		left.pressed.connect(func() -> void: rotate_selected(1, Input.is_key_pressed(KEY_SHIFT)))
		var angle := SpinBox.new()
		angle.name = "Rotation"
		angle.min_value = -180.0
		angle.max_value = 180.0
		angle.step = 0.5
		angle.suffix = "°"
		angle.value = float(chosen.get("rotation_deg", 0.0))
		angle.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		angle.tooltip_text = tr("The part's turn about the z axis of its attach point [°].")
		angle.get_line_edit().text_submitted.connect(func(_typed: String) -> void:
			angle.apply()
			set_rotation(part_name, angle.value))
		var right := Button.new()
		right.name = "TurnRight"
		right.text = "↻"
		right.tooltip_text = tr("Turn the part -15° about its attach axis; with Shift, -5°.")
		right.pressed.connect(func() -> void: rotate_selected(-1, Input.is_key_pressed(KEY_SHIFT)))
		turn.add_child(left)
		turn.add_child(angle)
		turn.add_child(right)
		_row(tr("Rotation"), turn)
	_heading(tr("Parameters passed down"))
	var passed := {}
	for value: Dictionary in chosen.get("parameters", []):
		passed[String(value.get("name", ""))] = String(value.get("text", ""))
	var own_names: Array[String] = []
	for value: Dictionary in _result.get("parameters", []):
		own_names.append(String(value.get("name", "")))
	var declared: Array = _declared_parameters(String(chosen.get("ref", "")))
	for parameter: Dictionary in declared:
		var key := String(parameter.get("name", ""))
		var field := LineEdit.new()
		field.name = "Pass_" + key
		field.text = String(passed.get(key, ""))
		field.placeholder_text = String(parameter.get("text", ""))
		field.tooltip_text = tr("Empty: the definition's default, {default}. A value with its unit, or an expression of the assembly's parameters.").format(
			{"default": String(parameter.get("text", ""))})
		field.text_submitted.connect(func(typed: String) -> void: set_parameter(part_name, key, typed.strip_edges()))
		var box := HBoxContainer.new()
		field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		box.add_child(field)
		if not own_names.is_empty():
			var link := MenuButton.new()
			link.name = "Link_" + key
			link.text = "⇣"
			link.tooltip_text = tr("Pass one of the assembly's parameters down to this one.")
			for own: String in own_names:
				link.get_popup().add_item(own)
			link.get_popup().index_pressed.connect(func(index: int) -> void: set_parameter(part_name, key, own_names[index]))
			box.add_child(link)
		_row(key, box, tr("Passed down from the assembly: {value}").format({"value": field.text}) if passed.has(key) else "",
				parameter.get("source"), passed.has(key))
	if declared.is_empty():
		var none := Label.new()
		none.text = tr("The definition has no parameters.")
		_grid.add_child(none)
	var remove := Button.new()
	remove.name = "RemovePart"
	remove.text = tr("Remove part")
	remove.tooltip_text = tr("Remove the part. A part others attach to is kept until they are removed.")
	remove.pressed.connect(func() -> void: remove_part(part_name))
	_grid.add_child(remove)


## The parameters the definition `ref` (a name or a SHA-256) declares, from the library: `{name, default, dimension, text}`.
func _declared_parameters(ref: String) -> Array:
	var entry := _catalogue.entry(ref)
	if entry.is_empty():
		entry = _catalogue.entry_named(ref)
	return entry.get("parameters", [])


## Shows a refusal's sentence. A refusal of a text typed in the Text tab (`typed`) shows there, at its line; a refused edit shows
## under the view, and the Text tab marks the line of the part it was for (`line`, 1-based; 0 marks none), since the line the backend
## names is one of the text it would have written. A refusal of the text the editor holds (`own_line`) marks the line it names.
func _show_refusal(error: Dictionary, typed: bool = false, line: int = 0, own_line: bool = false) -> void:
	var sentence := refusal_text(error)
	if sentence.is_empty():
		sentence = tr("The change was refused.")
	var column := 0
	if typed or own_line:
		var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
		line = int(error.get("line", args.get("line", 0)))
		column = int(error.get("column", args.get("column", 0)))
	_set_status("" if typed else sentence)
	_text_view.show_refusal(line, column, sentence if typed else "")


## The 1-based line of the part an edit names (the part itself, or the parent of a part added), or 0.
func _line_of_op(op: Dictionary) -> int:
	var named := String(op.get("parent", "")) if String(op.get("kind", "")) == "add_part" else String(op.get("name", ""))
	return int(part(named).get("line", 0)) if not named.is_empty() else 0


func _set_status(sentence: String) -> void:
	_status.text = sentence
	_status.visible = not sentence.is_empty()


func _update_buttons() -> void:
	_undo_button.disabled = _undo.is_empty()
	_redo_button.disabled = _redo.is_empty()
	title = tr("Assembly editor") + (" *" if is_modified() else "")


# --- input -------------------------------------------------------------------------------------------------

func _palette_drag_data(at: Vector2) -> Variant:
	var row := _palette.get_item_at_position(at)
	if row == null:
		return null
	var sha := String(row.get_metadata(0))
	var label := Label.new()
	label.text = row.get_text(0)
	_palette.set_drag_preview(label)
	_dragged = sha
	return {DRAG_TYPE: sha}


func _can_drop_entry(at: Vector2, data: Variant) -> bool:
	if not (data is Dictionary and (data as Dictionary).has(DRAG_TYPE)):
		return false
	var hit := hover_at(String(data[DRAG_TYPE]), at)
	return parts().is_empty() or not hit.is_empty()


func _drop_entry(at: Vector2, data: Variant) -> void:
	drop_at(String(data[DRAG_TYPE]), at)


func _notification(what: int) -> void:
	if what == NOTIFICATION_DRAG_END:
		_clear_candidate()


func _on_view_input(event: InputEvent) -> void:
	var button := event as InputEventMouseButton
	if button != null:
		match button.button_index:
			MOUSE_BUTTON_WHEEL_UP:
				zoom(0.9)
			MOUSE_BUTTON_WHEEL_DOWN:
				zoom(1.0 / 0.9)
			MOUSE_BUTTON_LEFT, MOUSE_BUTTON_RIGHT, MOUSE_BUTTON_MIDDLE:
				if button.pressed:
					_dragging_view = button.button_index
					_press_at = button.position
					_moved = false
				else:
					if button.button_index == MOUSE_BUTTON_LEFT and not _moved:
						select_part(part_at(button.position))
					_dragging_view = 0
		_container.accept_event()
		return
	var motion := event as InputEventMouseMotion
	if motion != null and _dragging_view != 0:
		if motion.position.distance_to(_press_at) > 3.0:
			_moved = true
		if _dragging_view == MOUSE_BUTTON_LEFT:
			orbit(-motion.relative.x * 0.008, motion.relative.y * 0.008)
		else:
			_pan(motion.relative)
		_container.accept_event()


func _on_parts_input(event: InputEvent) -> void:
	var key := event as InputEventKey
	if key != null and key.pressed and key.keycode == KEY_DELETE and _selected != ASSEMBLY_ROW:
		remove_part(_selected)
		_parts.accept_event()


func _on_close_requested() -> void:
	if is_modified():
		_close_confirm.popup_centered()
	else:
		hide()


func _backend_request(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)


func _mesh_request(method: String, params: Dictionary) -> IpcEnvelope:
	return await requester.call(method, params)
