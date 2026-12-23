class_name LibraryRadialItems
extends RefCounted
## The Library addon's items of the radial menu (T-274): what can be done with a placed object (edit, move, duplicate, array, delete), and
## the library items that can be added at the place under the pointer, in one click and one undo step.
##
## The Add ring sorts the library's own items by the words of their names: signals, masts and signs beside a track, trees on the ground.
## It names no item, so a pack's new signal or sign shows there by itself.

const SIGNAL := &"signal"
const MAST := &"mast"
const SIGN := &"sign"
const TREE := &"tree"
const SIGN_WORDS: Array[String] = ["sign", "board", "km", "marker", "plate"]
const MAST_WORDS: Array[String] = ["mast", "pole"]
## The offset from the track's axis an item added on a track gets, in metres to the right of the stations' direction; a click farther out
## than [constant OWN_OFFSET_M] keeps its own.
const TRACK_OFFSET_M := {SIGNAL: -3.1, MAST: -3.6, SIGN: -2.8}
const OWN_OFFSET_M := 2.0
const DUPLICATE_GAP_M := 1.0


static func register(menu: RadialMenu, editor: LibraryEditor, shell: UiShell) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, editor, shell))
	editor.thumbnails().ready_for.connect(func(_key: String, _texture: Texture2D) -> void: menu.queue_redraw())


static func items(context: RadialContext, editor: LibraryEditor, shell: UiShell) -> Array:
	if context.kind == RadialContext.OBJECT:
		return _object_items(context, editor, shell)
	if not context.on_track() and not context.on_ground():
		return []
	return [{
		"id": RadialItems.GROUP_ADD, "text": TranslationServer.translate("Add"), "icon": "radial_add", "order": RadialItems.ORDER_ADD,
		"enabled": context.has_position(), "why": TranslationServer.translate("The pointer meets no ground here."),
		"children": _add_children(context, editor),
	}]


# --- an object -------------------------------------------------------------------------------------------------------

static func _object_items(context: RadialContext, editor: LibraryEditor, shell: UiShell) -> Array:
	var object := editor.layer().object(context.id)
	var known := not object.is_empty()
	var generated := object.get("generator") != null
	var gone := TranslationServer.translate("This object is being read again.")
	var of_array := TranslationServer.translate("This object belongs to an array or a rule. Edit those values instead.")
	return [
		{
			"id": "edit_object", "text": TranslationServer.translate("Edit its values"), "icon": "radial_edit", "order": RadialItems.ORDER_EDIT,
			"enabled": known, "why": gone, "action": func() -> void: edit_object(editor, shell),
		},
		{
			"id": "move_object", "text": TranslationServer.translate("Move"), "icon": "radial_move", "order": RadialItems.ORDER_ADD,
			"enabled": known, "why": gone, "action": func() -> void: move_object(editor),
		},
		{
			"id": "duplicate_object", "text": TranslationServer.translate("Duplicate"), "icon": "copy", "order": RadialItems.ORDER_SECTION,
			"enabled": known, "why": gone, "action": func() -> void: duplicate_object(context.id, editor),
		},
		{
			"id": "array_object", "text": TranslationServer.translate("Array…"), "icon": "array_objects", "order": RadialItems.ORDER_PROFILE,
			"enabled": known and not generated, "why": of_array if generated else gone,
			"action": func() -> void: start_array(String(object.get("ref", "")), editor),
		},
		{
			"id": "delete_object", "text": TranslationServer.translate("Delete"), "icon": "radial_delete", "order": RadialItems.ORDER_DELETE,
			"danger": true, "enabled": known, "why": gone, "action": func() -> void: delete_object(context.id, editor),
		},
	]


## Puts the keyboard in the object's first field in the Inspector, which the selection shows from the end of the frame on.
static func edit_object(editor: LibraryEditor, shell: UiShell) -> void:
	shell.focus_regions().focus(UiShell.REGION_INSPECTOR)
	for _frame in 10:
		await shell.get_tree().process_frame
		if editor.section() == null:
			continue
		var fields := editor.section().find_children("*", "LineEdit", true, false)
		if not fields.is_empty():
			(fields[0] as LineEdit).grab_focus()
			(fields[0] as LineEdit).select_all()
			return


## Picks the object up: it follows the pointer until a click puts it down, which is one `object.move`.
static func move_object(editor: LibraryEditor) -> void:
	if editor.start_move():
		EventBus.status_message.emit(TranslationServer.translate("Move the pointer and click to put the object down. Esc leaves it where it was."))


static func start_array(ref: String, editor: LibraryEditor) -> void:
	editor.choose(ref)
	editor.start_tool(LibraryEditor.ARRAY)


## Coroutine. A second object beside the first, along the track or across the view: one `object.place`. It is selected.
static func duplicate_object(object_id: String, editor: LibraryEditor) -> void:
	var object := editor.layer().object(object_id)
	if object.is_empty():
		return
	var params := {
		"ref": String(object.get("ref", "")), "placement": shifted_placement(object["placement"], editor.layer().size_of(object_id) + DUPLICATE_GAP_M),
		"parameters": (object.get("parameters", {}) as Dictionary).duplicate(),
	}
	_after_place(await editor.send("object.place", params), TranslationServer.translate("Duplicated. Ctrl+Z removes the copy."))


## `placement` moved by `by_m`: along its track, or to the east.
static func shifted_placement(placement: Dictionary, by_m: float) -> Dictionary:
	var out := placement.duplicate()
	if String(placement.get("kind", "")) == "lrs":
		out["s"] = float(placement.get("s", 0.0)) + by_m
	else:
		out["e"] = float(placement.get("e", 0.0)) + by_m
	return out


## Coroutine. One `object.delete`, one history entry.
static func delete_object(object_id: String, editor: LibraryEditor) -> void:
	var envelope := await editor.send("object.delete", {"ids": [object_id]})
	if envelope == null or envelope.type != "res":
		_say_refusal(envelope)
		return
	if Session.selection().kind() == SelectionState.KIND_OBJECT and Session.selection().id() == object_id:
		Session.selection().clear()
	EventBus.status_message.emit(TranslationServer.translate("The object is deleted. Ctrl+Z brings it back."))


# --- adding ----------------------------------------------------------------------------------------------------------

static func _add_children(context: RadialContext, editor: LibraryEditor) -> Array:
	var entries := editor.catalogue().entries()
	var out: Array = []
	if context.on_track():
		var why := TranslationServer.translate("The library has none for this kind of track.")
		out.append(_role_item(SIGNAL, TranslationServer.translate("Signal"), "radial_signal", 10, why, context, editor, entries))
		out.append(_role_item(MAST, TranslationServer.translate("Mast"), "radial_mast", 20, why, context, editor, entries))
		out.append(_role_item(SIGN, TranslationServer.translate("Sign"), "radial_sign", 30, why, context, editor, entries))
	else:
		out.append(_role_item(TREE, TranslationServer.translate("Tree"), "radial_tree", 10,
			TranslationServer.translate("The library has no tree."), context, editor, entries))
	out.append({
		"id": "from_library", "text": TranslationServer.translate("From the library…"), "icon": "library", "order": 90,
		"action": func() -> void: choose_and_place(editor),
	})
	return out


## The Add item of a role: the one library item of that role, or a ring of them with their pictures.
static func _role_item(role: StringName, text: String, icon: String, order: int, why: String, context: RadialContext, editor: LibraryEditor,
		entries: Array[Dictionary]) -> Dictionary:
	var found := entries_of(role, entries, context.track_mode if context.on_track() else "")
	var item := {"id": "add_%s" % role, "text": text, "icon": icon, "order": order, "enabled": not found.is_empty(), "why": why}
	if found.size() == 1:
		item["action"] = func() -> void: add_here(found[0], role, context, editor)
	elif found.size() > 1:
		item["children"] = func() -> Array: return _entry_items(found, role, icon, context, editor)
	return item


## The items of a role's own ring, made when it opens: a picture not drawn yet is asked for then, and shows once it is there.
static func _entry_items(found: Array[Dictionary], role: StringName, icon: String, context: RadialContext, editor: LibraryEditor) -> Array:
	var children: Array = []
	for entry: Dictionary in found:
		if editor.thumbnails().cached(entry) == null:
			editor.thumbnails().thumbnail(entry)
		children.append({
			"id": "add:%s" % String(entry.get("sha256", "")), "text": title_of(String(entry.get("name", ""))), "order": children.size(),
			"icon": func() -> Variant:
				var picture := editor.thumbnails().cached(entry)
				return picture if picture != null else icon,
			"action": func() -> void: add_here(entry, role, context, editor),
		})
	return children


## The library's entries of `role` that serve `mode` (every mode when it is empty): whole assemblies before single parts, then by name.
static func entries_of(role: StringName, entries: Array[Dictionary], mode: String) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for entry in entries:
		if role_of(entry) == role and (mode.is_empty() or (entry.get("modes", []) as Array).has(mode)):
			out.append(entry)
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var parts_a := (a.get("mesh_keys", []) as Array).size()
		var parts_b := (b.get("mesh_keys", []) as Array).size()
		return parts_a > parts_b if parts_a != parts_b else String(a.get("name", "")) < String(b.get("name", "")))
	return out


## The role of a library entry on the Add ring, from its kind and the words of its name; &"" for the rest.
static func role_of(entry: Dictionary) -> StringName:
	if String(entry.get("kind", "")) == "vegetation":
		return TREE
	var words := String(entry.get("name", "")).to_lower().split("_", false)
	if words.has("signal"):
		return SIGNAL
	for word in SIGN_WORDS:
		if words.has(word):
			return SIGN
	for word in MAST_WORDS:
		if words.has(word):
			return MAST
	return &""


## An entry's name as a person reads it: "signal_post" is "Signal post".
static func title_of(entry_name: String) -> String:
	var words := entry_name.replace("_", " ").strip_edges()
	return words.left(1).to_upper() + words.substr(1)


## The offset (left positive) an item of `role` is placed at beside a track clicked at `clicked`.
static func track_offset(role: StringName, clicked: float) -> float:
	if not is_nan(clicked) and absf(clicked) > OWN_OFFSET_M:
		return clicked
	return float(TRACK_OFFSET_M.get(role, 0.0))


## The `object.preview` of `entry` at the hit: on a track at its station beside the axis, elsewhere at the point itself.
static func preview_params(entry: Dictionary, role: StringName, context: RadialContext) -> Dictionary:
	var render := Origin.render_origin()
	var enh := Origin.from_render64(PackedFloat64Array([context.position[0] - render[0], context.position[1] - render[1], context.position[2] - render[2]]))
	var on_track := context.on_track()
	var params := {
		"ref": String(entry.get("sha256", "")), "pointer": {"e": enh[0], "n": enh[1], "h": enh[2]}, "parameters": {},
		"snap": {"track": on_track, "station_step": 0.0, "offset_step": 0.0, "attach": false, "height_ref": null if on_track else "absolute"},
		"heading": 0.0,
	}
	if on_track:
		params["keep_s"] = context.station
		params["keep_y"] = track_offset(role, context.offset)
	return params


## Coroutine. Places `entry` at the hit: the backend's `object.preview` gives the placement, and one `object.place` keeps it.
static func add_here(entry: Dictionary, role: StringName, context: RadialContext, editor: LibraryEditor) -> void:
	var previewed := await editor.send("object.preview", preview_params(entry, role, context))
	if previewed == null or previewed.type != "res" or not previewed.result.get("placement") is Dictionary:
		_say_refusal(previewed)
		return
	var placement := (previewed.result["placement"] as Dictionary).duplicate()
	var placed := await editor.send("object.place", {"ref": String(entry.get("sha256", "")), "placement": placement, "parameters": {}})
	_after_place(placed, TranslationServer.translate("%s added. Ctrl+Z removes it.") % title_of(String(entry.get("name", ""))))


static func _after_place(envelope: IpcEnvelope, said: String) -> void:
	if envelope == null or envelope.type != "res":
		_say_refusal(envelope)
		return
	Session.selection().select(SelectionState.KIND_OBJECT, String(envelope.result.get("object_id", "")))
	EventBus.status_message.emit(said)


static func _say_refusal(envelope: IpcEnvelope) -> void:
	var said := ""
	if envelope != null:
		said = Messages.of_error(envelope.error) if envelope.type != "res" else Messages.of_error(envelope.result)
	EventBus.status_message.emit(said if not said.is_empty() else TranslationServer.translate("This could not be done here."))


## The library opens; with an item already chosen there, the Place tool starts with it.
static func choose_and_place(editor: LibraryEditor) -> void:
	editor.show_panel(true)
	if not editor.chosen().is_empty():
		editor.start_tool(LibraryEditor.PLACE)
	else:
		EventBus.status_message.emit(TranslationServer.translate("Choose an item in the library, then Place."))
