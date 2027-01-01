class_name IfcSection
extends VBoxContainer
## The Inspector's IFC section of the design objects (T-227, contract 4): the IFC class and predefined type the export writes
## for the selection, where they come from (the user's override, the item's own class, or the mapping table), and the
## GlobalId with a copy button, all read with `ifc.mapping`. The class picker lists `ifc.classes` and can be searched; the
## type picker shows the class's enumeration only, USERDEFINED included as the class lists it. Apply sends `entity.set_ifc` for every id of
## the selection in one command, and Reset clears their override the same way. The section reads the mapping again on every
## revision change. A refusal is shown beside the buttons as its key's sentence, and nothing is changed.
##
## The Inspector keeps one section and moves it between rebuilds, like [DesignSections], so a reply it still awaits finds it
## alive.

const USERDEFINED := "USERDEFINED"
const SOURCES: Array[String] = ["override", "item", "table"]
const LIST_HEIGHT_PX := 120.0
## The value of the type picker's first item: no predefined type.
const NO_TYPE := ""

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it with a stub.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

## The classes `ifc.classes` gave, shared by every section: [{ifc_class, predefined_types}], sorted by name.
static var _classes: Array[Dictionary] = []

var _ids := PackedStringArray()
var _entries: Array[Dictionary] = []
var _class_value: Label
var _type_value: Label
var _source_value: Label
var _gid_value: Label
var _copy: Button
var _search: LineEdit
var _class_list: ItemList
var _type_choice: OptionButton
var _apply: Button
var _reset: Button
var _error: Label
var _generation := 0
var _pending := 0
var _loading := false


static func objects_text(count: int) -> String:
	return TranslationServer.translate_plural("%s object", "%s objects", count) % Fmt.count(count, true)


## The sentence for where a class comes from.
static func source_text(source: Variant) -> String:
	match String(source) if source != null else "":
		"override":
			return TranslationServer.translate("Your override")
		"item":
			return TranslationServer.translate("The item's own class")
		"table":
			return TranslationServer.translate("The mapping table")
	return TranslationServer.translate("Not mapped: the export leaves it out")


## The `entity.set_ifc` params of Apply: every id of the selection, the class, and the type chosen from the class's
## enumeration (USERDEFINED is sent as itself), or null when no type is chosen. The section offers no free text (F-4 of
## T-227): a user-defined type's own name is not stored yet.
static func apply_params(ids: PackedStringArray, ifc_class: String, type_choice: String) -> Dictionary:
	var predefined: Variant = type_choice if not type_choice.is_empty() else null
	return {"ids": Array(ids), "ifc_class": ifc_class, "predefined_type": predefined}


## The `entity.set_ifc` params of Reset: every id of the selection, both values null, which clears the override.
static func reset_params(ids: PackedStringArray) -> Dictionary:
	return {"ids": Array(ids), "ifc_class": null, "predefined_type": null}


## The classes whose name holds `query` (case ignored), in the list's order.
static func filter_classes(classes: Array[Dictionary], query: String) -> Array[Dictionary]:
	var wanted := query.strip_edges().to_lower()
	var found: Array[Dictionary] = []
	for entry in classes:
		if wanted.is_empty() or String(entry.get("ifc_class", "")).to_lower().contains(wanted):
			found.append(entry)
	return found


## Forgets the shared class list (tests).
static func clear_class_cache() -> void:
	_classes.clear()


var _stale := false


func _ready() -> void:
	name = "IfcSection"
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 4)
	var heading := Label.new()
	heading.name = "Heading"
	heading.text = tr("IFC")
	heading.theme_type_variation = &"PanelTitle"
	add_child(heading)
	_class_value = _value_row(&"class", tr("Class"))
	_type_value = _value_row(&"type", tr("Predefined type"))
	_source_value = _value_row(&"source", tr("From", "class source"))
	var gid_row := HBoxContainer.new()
	gid_row.name = "GlobalIdRow"
	_gid_value = Label.new()
	_gid_value.name = "GlobalId"
	_gid_value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_gid_value.clip_text = true
	_gid_value.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_gid_value.mouse_filter = Control.MOUSE_FILTER_PASS
	gid_row.add_child(_gid_value)
	_copy = Button.new()
	_copy.name = "CopyGlobalId"
	_copy.text = tr("Copy")
	_copy.tooltip_text = tr("Copy the GlobalId the export writes for this object.")
	_copy.focus_mode = Control.FOCUS_ALL
	_copy.pressed.connect(copy_global_id)
	gid_row.add_child(_copy)
	_add_caption(tr("GlobalId"))
	add_child(gid_row)

	_add_caption(tr("Override the class"))
	_search = LineEdit.new()
	_search.name = "ClassSearch"
	_search.placeholder_text = tr("Search the IFC 4.3 classes")
	_search.clear_button_enabled = true
	_search.text_changed.connect(func(_text: String) -> void: _fill_classes())
	add_child(_search)
	_class_list = ItemList.new()
	_class_list.name = "Classes"
	_class_list.custom_minimum_size = Vector2(0.0, LIST_HEIGHT_PX)
	_class_list.item_selected.connect(func(_index: int) -> void: _fill_types(""))
	add_child(_class_list)
	var type_row := HBoxContainer.new()
	type_row.name = "TypeRow"
	_type_choice = OptionButton.new()
	_type_choice.name = "TypeChoice"
	_type_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_type_choice.fit_to_longest_item = false
	_type_choice.clip_text = true
	_type_choice.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_type_choice.item_selected.connect(func(index: int) -> void: _type_choice.tooltip_text = _type_choice.get_item_text(index))
	type_row.add_child(_type_choice)
	add_child(type_row)
	var buttons := HBoxContainer.new()
	buttons.name = "Buttons"
	_apply = Button.new()
	_apply.name = "Apply"
	_apply.text = tr("Apply")
	_apply.tooltip_text = tr("Set this class and type on the selected objects, in one step you can undo.")
	_apply.pressed.connect(apply)
	buttons.add_child(_apply)
	_reset = Button.new()
	_reset.name = "Reset"
	_reset.text = tr("Reset")
	_reset.tooltip_text = tr("Clear your override: the item's class or the mapping table applies again.")
	_reset.pressed.connect(reset)
	buttons.add_child(_reset)
	add_child(buttons)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)
	Backend.document_changed.connect(_on_document_changed)


## Shows the IFC mapping of `ids` (the selection) and reads it.
func show_entities(ids: PackedStringArray) -> void:
	_ids = ids
	_entries.clear()
	_show_error("")
	_show_entries()
	await reload()


## The ids the section shows.
func ids() -> PackedStringArray:
	return _ids


## Coroutine: reads `ifc.mapping` for the ids, and `ifc.classes` once.
func reload() -> void:
	if _ids.is_empty():
		return
	_generation += 1
	var generation := _generation
	_loading = true
	if _classes.is_empty():
		var listed: IpcEnvelope = await requester.call("ifc.classes", {})
		if listed != null and listed.type == "res" and _classes.is_empty():
			for entry: Variant in listed.result.get("classes", []):
				if entry is Dictionary:
					_classes.append(entry)
			_classes.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a["ifc_class"]) < String(b["ifc_class"]))
	var reply: IpcEnvelope = await requester.call("ifc.mapping", {"ids": Array(_ids)})
	if generation != _generation:
		return
	_loading = false
	if reply == null or reply.type != "res":
		_entries.clear()
		_show_entries()
		if reply != null:
			_show_error(Messages.of_error(reply.error))
		return
	_entries.clear()
	for entry: Variant in reply.result.get("entries", []):
		if entry is Dictionary:
			_entries.append(entry)
	_show_entries()


func is_loading() -> bool:
	return _loading


func is_pending() -> bool:
	return _pending > 0


## The mapping entries `ifc.mapping` gave, one per id.
func entries() -> Array[Dictionary]:
	return _entries


func class_text() -> String:
	return _class_value.text


func type_text() -> String:
	return _type_value.text


func source_label() -> String:
	return _source_value.text


func global_id_text() -> String:
	return _gid_value.text


func search_field() -> LineEdit:
	return _search


func class_list() -> ItemList:
	return _class_list


func type_choice() -> OptionButton:
	return _type_choice


func apply_button() -> Button:
	return _apply


func reset_button() -> Button:
	return _reset


func copy_button() -> Button:
	return _copy


func error_text() -> String:
	return _error.text if _error.visible else ""


## Picks `ifc_class` in the class list (clearing the search when it hides it) and fills the type picker.
func choose_class(ifc_class: String, predefined_type: String = "") -> void:
	if filter_classes(_classes, _search.text).filter(func(e: Dictionary) -> bool: return e["ifc_class"] == ifc_class).is_empty():
		_search.text = ""
		_fill_classes()
	for index in _class_list.item_count:
		if String(_class_list.get_item_metadata(index)) == ifc_class:
			_class_list.select(index)
			_class_list.ensure_current_is_visible()
			break
	_fill_types(predefined_type)


## The class chosen in the list, or "".
func chosen_class() -> String:
	var picked := _class_list.get_selected_items()
	return "" if picked.is_empty() else String(_class_list.get_item_metadata(picked[0]))


## Copies the GlobalId shown to the clipboard and returns it.
func copy_global_id() -> String:
	var shown := String(_entries[0].get("global_id", "")) if not _entries.is_empty() else ""
	if not shown.is_empty():
		DisplayServer.clipboard_set(shown)
	return shown


## Coroutine: Apply. Sends `entity.set_ifc` for the whole selection; a refusal is shown and changes nothing.
func apply() -> IpcEnvelope:
	var ifc_class := chosen_class()
	if ifc_class.is_empty():
		_show_error(tr("Choose a class first."))
		return null
	var choice := String(_type_choice.get_item_metadata(_type_choice.selected)) if _type_choice.selected >= 0 else NO_TYPE
	return await _send(apply_params(_ids, ifc_class, choice))


## Coroutine: Reset. Clears the override of the whole selection.
func reset() -> IpcEnvelope:
	return await _send(reset_params(_ids))


func _send(params: Dictionary) -> IpcEnvelope:
	if _ids.is_empty():
		return null
	_show_error("")
	_pending += 1
	var reply: IpcEnvelope = await requester.call("entity.set_ifc", params)
	_pending -= 1
	if reply == null:
		return null
	if reply.type != "res":
		_show_error(Messages.of_error(reply.error))
		return reply
	await reload()
	return reply


func _on_document_changed(_change: Dictionary) -> void:
	if _ids.is_empty() or _pending > 0:
		return
	if not is_visible_in_tree():
		_stale = true  # read when it is seen again (T-350: it stands under "More properties")
		return
	reload()


func _notification(what: int) -> void:
	if what == NOTIFICATION_VISIBILITY_CHANGED and _stale and is_visible_in_tree():
		_stale = false
		reload()


func _show_entries() -> void:
	var first: Dictionary = _entries[0] if not _entries.is_empty() else {}
	var several := _ids.size() > 1
	var same := true
	for entry in _entries:
		if entry.get("ifc_class") != first.get("ifc_class") or entry.get("predefined_type") != first.get("predefined_type"):
			same = false
	if first.is_empty():
		_class_value.text = tr("Reading…") if not _ids.is_empty() else ""
		_type_value.text = ""
		_source_value.text = ""
		_gid_value.text = ""
	elif several and not same:
		_class_value.text = tr("Several classes")
		_type_value.text = tr("Several types")
		_source_value.text = ""
		_gid_value.text = objects_text(_entries.size())
	else:
		var ifc_class: Variant = first.get("ifc_class")
		_class_value.text = String(ifc_class) if ifc_class != null else tr("None")
		var predefined: Variant = first.get("predefined_type")
		_type_value.text = String(predefined) if predefined != null else tr("None")
		_source_value.text = source_text(first.get("source"))
		_gid_value.text = String(first.get("global_id", "")) if not several else objects_text(_entries.size())
	_copy.disabled = first.is_empty() or several
	for value: Label in [_class_value, _type_value, _source_value, _gid_value]:
		value.tooltip_text = value.text
	_fill_classes()
	if not first.is_empty() and first.get("ifc_class") != null:
		choose_class(String(first["ifc_class"]), String(first.get("predefined_type", "")) if first.get("predefined_type") != null else "")
	var overridden := false
	for entry in _entries:
		if str(entry.get("source")) == "override":  # an unmapped entry has a null source
			overridden = true
	_reset.disabled = not overridden
	_apply.disabled = _ids.is_empty()


func _fill_classes() -> void:
	var keep := chosen_class()
	_class_list.clear()
	for entry in filter_classes(_classes, _search.text):
		var index := _class_list.add_item(String(entry["ifc_class"]))
		_class_list.set_item_metadata(index, String(entry["ifc_class"]))
		if String(entry["ifc_class"]) == keep:
			_class_list.select(index)


func _fill_types(selected: String) -> void:
	_type_choice.clear()
	_type_choice.add_item(tr("No predefined type"))
	_type_choice.set_item_metadata(0, NO_TYPE)
	var ifc_class := chosen_class()
	var types: Array = []
	for entry in _classes:
		if String(entry["ifc_class"]) == ifc_class:
			var listed: Variant = entry.get("predefined_types")
			types = listed if listed is Array else []
	var pick := 0
	var known := false
	for item: Variant in types:
		var index := _type_choice.item_count
		_type_choice.add_item(String(item))
		_type_choice.set_item_metadata(index, String(item))
		if String(item) == selected:
			pick = index
			known = true
	# A type outside the enumeration is written as USERDEFINED, so the picker shows that.
	if not selected.is_empty() and not known:
		for index in _type_choice.item_count:
			if String(_type_choice.get_item_metadata(index)) == USERDEFINED:
				pick = index
	_type_choice.select(pick)
	_type_choice.tooltip_text = _type_choice.text


func _show_error(sentence: String) -> void:
	_error.text = sentence
	_error.visible = not sentence.is_empty()


func _add_caption(text: String) -> void:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"MutedLabel"
	add_child(label)


func _value_row(key: StringName, caption: String) -> Label:
	var row := HBoxContainer.new()
	row.name = "Row_%s" % String(key)
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size.x = 110.0
	label.theme_type_variation = &"MutedLabel"
	row.add_child(label)
	var value := Label.new()
	value.name = "Value"
	value.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	value.clip_text = true
	value.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	value.mouse_filter = Control.MOUSE_FILTER_PASS
	row.add_child(value)
	add_child(row)
	return value
