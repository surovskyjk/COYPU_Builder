class_name ShellRadialItems
extends RefCounted
## The radial menu's items of the shell itself (T-274): the View group (frame it, its properties, the layers, its coordinates), the profile
## at a station, and the edits of a context object. The camera's moves are the composition root's, which gives them as Callables.

## The source the menu names on [signal EventBus.station_hovered].
const CURSOR_SOURCE := &"radial_menu"

## The layers' visibility before "Show only", by layer id; empty while every layer is as the user left it.
static var _shown_before := {}


## Registers the shell's items on `menu`. `frame` and `stand` are `(context: RadialContext) -> void`: the camera frames the hit, and stands
## on it.
static func register(menu: RadialMenu, shell: UiShell, frame: Callable, stand: Callable) -> void:
	menu.register(func(context: RadialContext) -> Array: return items(context, shell, frame, stand))


static func items(context: RadialContext, shell: UiShell, frame: Callable, stand: Callable) -> Array:
	var out: Array = [_view_group(context, shell, frame)]
	if context.has_station() and not context.on_ground() and context.kind != RadialContext.CONTEXT and context.kind != RadialContext.OBJECT:
		out.append(_profile_item(context, shell))
	if context.on_ground():
		out.append({
			"id": "stand", "text": TranslationServer.translate("View from here"), "icon": "radial_stand", "order": RadialItems.ORDER_PROFILE,
			"enabled": context.has_position(), "why": TranslationServer.translate("The pointer meets no ground here."),
			"action": func() -> void: stand.call(context),
		})
	if context.kind == RadialContext.CONTEXT:
		out.append_array(_context_object_items(context, shell))
	return out


static func _view_group(context: RadialContext, shell: UiShell, frame: Callable) -> Dictionary:
	var children: Array = [
		{
			"id": "frame", "text": TranslationServer.translate("Frame it"), "icon": "radial_frame", "order": 10,
			"enabled": context.has_position(), "why": TranslationServer.translate("There is nothing here to frame."),
			"action": func() -> void: frame.call(context),
		},
		{
			"id": "properties", "icon": "radial_properties", "order": 20,
			"text": TranslationServer.translate("Project properties") if context.on_ground() else TranslationServer.translate("Properties"),
			"action": func() -> void: show_properties(context, shell),
		},
		{
			"id": "copy_coordinates", "text": TranslationServer.translate("Copy coordinates"), "icon": "radial_coordinates", "order": 30,
			"enabled": context.has_position(), "why": TranslationServer.translate("The pointer meets no ground here."),
			"action": func() -> void: copy_coordinates(context),
		},
	]
	children.append_array(_layer_items(context))
	return {
		"id": RadialItems.GROUP_VIEW, "text": TranslationServer.translate("View"), "icon": "eye_open", "order": RadialItems.ORDER_VIEW,
		"children": children,
	}


## Hide and Show only act on the layer the hit is drawn in, as the Layers panel's eye does, and name it.
static func _layer_items(context: RadialContext) -> Array:
	var layer := layer_entry(context.layer_id)
	var layer_name := LayersPanel.layer_title(context.layer_id, String(layer.get("name", "")))
	var why := TranslationServer.translate("Nothing here belongs to a layer.")
	var out: Array = [{
		"id": "hide_layer", "icon": "eye_closed", "order": 40,
		"text": TranslationServer.translate("Hide the layer “%s”") % layer_name if not layer.is_empty() else TranslationServer.translate("Hide"),
		"enabled": not layer.is_empty(), "why": why,
		"action": func() -> void: hide_layer(context.layer_id, layer_name),
	}]
	if not _shown_before.is_empty():
		out.append({
			"id": "show_all", "icon": "eye_open", "order": 50, "text": TranslationServer.translate("Show the other layers again"),
			"action": show_all_layers,
		})
	else:
		out.append({
			"id": "show_only", "icon": "radial_only", "order": 50,
			"text": TranslationServer.translate("Show only “%s”") % layer_name if not layer.is_empty() else TranslationServer.translate("Show only this"),
			"enabled": not layer.is_empty(), "why": why,
			"action": func() -> void: show_only_layer(context.layer_id, layer_name),
		})
	return out


static func layer_entry(layer_id: String) -> Dictionary:
	for entry: Dictionary in Session.layers().layers():
		if String(entry["layer_id"]) == layer_id:
			return entry
	return {}


static func hide_layer(layer_id: String, layer_name: String) -> void:
	Session.layers().set_visible(layer_id, false)
	EventBus.status_message.emit(TranslationServer.translate("“%s” is hidden. Its eye in the Layers panel shows it again.") % layer_name)


## Hides every layer but `layer_id`, the group it is in and the layers inside it.
static func show_only_layer(layer_id: String, layer_name: String) -> void:
	_shown_before = {}
	for entry: Dictionary in Session.layers().layers():
		var other := String(entry["layer_id"])
		_shown_before[other] = Session.layers().is_visible(other)
		var kept := other == layer_id or other.begins_with(layer_id + ".") or layer_id.begins_with(other + ".")
		if not kept:
			Session.layers().set_visible(other, false)
	EventBus.status_message.emit(TranslationServer.translate("Only “%s” is shown. Right-click ▸ View brings the others back.") % layer_name)


static func show_all_layers() -> void:
	for layer_id: String in _shown_before:
		if not layer_entry(layer_id).is_empty():
			Session.layers().set_visible(layer_id, bool(_shown_before[layer_id]))
	_shown_before = {}


## The Inspector shows the hit, which is selected when the menu opens; the ground shows the project.
static func show_properties(context: RadialContext, shell: UiShell) -> void:
	if context.on_ground():
		Session.selection().clear()
	if shell != null and shell.focus_regions() != null:
		shell.focus_regions().focus(UiShell.REGION_INSPECTOR)


## The hit's place as `E N H` in the project's coordinate system, in metres to the millimetre: plain numbers, to be pasted into other
## programs.
static func coordinates_text(position: PackedFloat64Array) -> String:
	var render := Origin.render_origin()
	var enh := Origin.from_render64(PackedFloat64Array([position[0] - render[0], position[1] - render[1], position[2] - render[2]]))
	return "%s %s %s" % [Fmt.number(enh[0], 3, true), Fmt.number(enh[1], 3, true), Fmt.number(enh[2], 3, true)]


static func copy_coordinates(context: RadialContext) -> void:
	var text := coordinates_text(context.position)
	DisplayServer.clipboard_set(text)
	EventBus.status_message.emit(TranslationServer.translate("Copied E N H: %s") % text)


static func _profile_item(context: RadialContext, shell: UiShell) -> Dictionary:
	return {
		"id": "profile_here", "text": TranslationServer.translate("Profile here"), "icon": "radial_profile", "order": RadialItems.ORDER_PROFILE,
		"action": func() -> void: show_profile(context, shell),
	}


## The Profile tab opens with the shared station cursor at the hit's station.
static func show_profile(context: RadialContext, shell: UiShell) -> void:
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_PROFILE)
	EventBus.station_hovered.emit(context.track_id, context.station, CURSOR_SOURCE)
	if shell.profile_panel().alignment_id() == context.track_id:
		shell.profile_panel().set_cursor(context.station)


## A building's, a tree's or a water's own edits: the ones its Inspector card has.
static func _context_object_items(context: RadialContext, shell: UiShell) -> Array:
	var out: Array = [{
		"id": "hide_object", "text": TranslationServer.translate("Hide this object"), "icon": "eye_closed", "order": RadialItems.ORDER_DELETE,
		"action": func() -> void: hide_context_object(context.record),
	}]
	var building := String(context.record.get("kind", "")) == "buildings"
	out.append({
		"id": "override_height", "text": TranslationServer.translate("Override height…"), "icon": "radial_height", "order": RadialItems.ORDER_EDIT,
		"enabled": building, "why": TranslationServer.translate("Only a building's height can be overridden."),
		"action": func() -> void: shell.inspector_panel().height_requested.emit(context.record),
	})
	return out


## Coroutine. Hides one object of a source, as "Hide this object" in the Inspector does. It is no history entry: the "Hidden objects…" of its source
## lists it and shows it again.
static func hide_context_object(info: Dictionary) -> void:
	var override := Session.override_of(String(info.get("id", "")))
	var reply: Dictionary = await Session.set_context_override(String(info.get("id", "")), String(info.get("kind", "")), true,
		override.get("height_m"), String(override.get("note", "")))
	if reply.has("error"):
		EventBus.status_message.emit(TranslationServer.translate("Could not change this object: %s") % Messages.of_error(reply))
	else:
		EventBus.status_message.emit(TranslationServer.translate("The object is hidden. “Hidden objects…” in the menu of its source shows it again."))
