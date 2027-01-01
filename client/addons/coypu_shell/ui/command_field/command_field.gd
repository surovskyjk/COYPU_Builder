class_name CommandField
extends PanelContainer
## The command field (T-352): one text finds commands, objects, stations and kilometres, and shows where a command lives. [UiShell] opens it
## with Ctrl+K or a click on the field of the header; the keys are its own while it is open.

## The place `station` of the track `alignment_id` is to be shown.
signal station_asked(alignment_id: String, station: float)
## An object was chosen in the list; its row in Layers is selected already.
signal place_asked(kind: StringName, id: String)

const COMMANDS_MAX := 6
const OBJECTS_MAX := 5
const STATIONS_MAX := 3
const WIDTH_PX := 460.0

var _ribbon: Ribbon
var _layers: LayersPanel
var _stops := Callable()  # () -> Array[Dictionary]: {name, station, alignment_id}
var _track := Callable()  # () -> Dictionary: the track a kilometre is on, as [method Session.alignments] lists it, or {}
var _text: LineEdit
var _list: VBoxContainer
var _note: Label
var _rows: Array[CommandRow] = []
var _entries: Array[Dictionary] = []  # of the rows, in their order
var _at := -1
var _back: Control  # what had the focus
var _commands: Array[Dictionary] = []  # read as the field opens
var _things: Array[Dictionary] = []
var _keys: _KeysFirst


## Takes the field's keys before a tool that is on: the last node of the tree hears them first, and Esc would end the tool.
class _KeysFirst extends Node:
	var take := Callable()

	func _input(event: InputEvent) -> void:
		var key := event as InputEventKey
		if key != null and key.pressed and take.call(key):
			get_viewport().set_input_as_handled()


func _init() -> void:
	name = "CommandField"
	visible = false
	z_index = 50
	theme_type_variation = &"CommandPanel"
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 0)
	add_child(column)
	_text = LineEdit.new()
	_text.name = "Text"
	_text.placeholder_text = placeholder()
	_text.accessibility_name = tr("Command, object or km")
	_text.text_changed.connect(func(_now: String) -> void: refresh())
	column.add_child(_text)
	_list = VBoxContainer.new()
	_list.add_theme_constant_override(&"separation", 0)
	column.add_child(_list)
	var around := MarginContainer.new()
	for side: String in ["margin_left", "margin_right"]:
		around.add_theme_constant_override(side, int(CommandRow.MARGIN_PX))
	for side: String in ["margin_top", "margin_bottom"]:
		around.add_theme_constant_override(side, 6)
	column.add_child(around)
	_note = Label.new()
	_note.name = "Note"
	_note.theme_type_variation = &"HintLabel"
	_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_note.custom_minimum_size.x = WIDTH_PX - 2.0 * CommandRow.MARGIN_PX - 2.0
	minimum_size_changed.connect(reset_size)
	around.add_child(_note)


static func placeholder() -> String:
	return TranslationServer.translate("Command, object or km (Ctrl K)")


func setup(ribbon: Ribbon, layers: LayersPanel, stops: Callable, track: Callable) -> void:
	_ribbon = ribbon
	_layers = layers
	_stops = stops
	_track = track


func is_open() -> bool:
	return visible


## Opens the field with its right end at `right` and its top at `top`, and takes the keys.
func open(right: float, top: float) -> void:
	if visible:
		return
	_back = get_viewport().gui_get_focus_owner()
	position = Vector2(maxf(right - WIDTH_PX, 0.0), top)
	visible = true
	_keys = _KeysFirst.new()
	_keys.take = _on_key
	get_window().add_child(_keys)
	_commands = _ribbon.findable()
	_things = _objects()
	_text.clear()
	refresh()
	_text.grab_focus()


## Closes the field. With `give_back` the focus goes back to where it was.
func close(give_back := true) -> void:
	if not visible:
		return
	visible = false
	_drop_keys()
	if give_back and is_instance_valid(_back) and _back.is_visible_in_tree():
		_back.grab_focus()
	else:
		_text.release_focus()
	_back = null


func _exit_tree() -> void:
	_drop_keys()


func _drop_keys() -> void:
	if is_instance_valid(_keys):
		_keys.set_process_input(false)
		_keys.queue_free()
	_keys = null


func text_field() -> LineEdit:
	return _text


func note_text() -> String:
	return _note.text


## The names of the results, in their order.
func names() -> PackedStringArray:
	var out := PackedStringArray()
	for entry in _entries:
		out.append(String(entry["name"]))
	return out


func current_index() -> int:
	return _at


## Lists what answers the text now.
func refresh() -> void:
	for child in _list.get_children():
		_list.remove_child(child)
		child.queue_free()
	_rows.clear()
	_entries.clear()
	_at = -1
	var query := _text.text.strip_edges()
	if not query.is_empty():
		_add_group(tr("Chainage"), _kilometre(query), query)
		_add_group(tr("Commands"), CommandSearch.find(query, _commands, COMMANDS_MAX), query)
		_add_group(tr("Objects"), CommandSearch.find(query, _things, OBJECTS_MAX), query)
		_add_group(tr("Stops"), CommandSearch.find(query, _stations(), STATIONS_MAX), query)
	_choose(0 if not _entries.is_empty() else -1)
	reset_size()


func _add_group(title: String, entries: Array[Dictionary], query: String) -> void:
	if entries.is_empty():
		return
	var head := CommandRow.new()
	head.heading = true
	head.title = title
	_list.add_child(head)
	for entry in entries:
		var row := CommandRow.new()
		row.title = String(entry["name"])
		row.where = String(entry.get("where", ""))
		row.off = entry.has("reason")
		row.marks = CommandSearch.marks(query, row.title)
		var index := _entries.size()
		row.pressed.connect(func() -> void: take(index))
		row.mouse_entered.connect(func() -> void: _choose(index))
		_entries.append(entry)
		_rows.append(row)
		_list.add_child(row)


func _objects() -> Array[Dictionary]:
	var out := _layers.findable()
	for entry in out:
		entry["run"] = _show_object.bind(entry["kind"], String(entry["id"]))
	return out


## Selects the object and asks for its place. A track is shown at its start.
func _show_object(kind: StringName, id: String) -> void:
	_layers.choose(kind, id)
	if kind != LayersPanel.ROW_ALIGNMENT:
		place_asked.emit(kind, id)
		return
	for alignment: Dictionary in Session.alignments():
		if String(alignment.get("alignment_id", "")) == id:
			station_asked.emit(id, float(alignment.get("station_start", 0.0)))


func _stations() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for stop: Dictionary in _stops.call():
		out.append({"name": stop["name"], "where": Fmt.station(float(stop["station"])),
			"run": station_asked.emit.bind(String(stop["alignment_id"]), float(stop["station"]))})
	return out


func _kilometre(query: String) -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	var station := CommandSearch.station_of(query)
	var track: Dictionary = _track.call()
	if is_nan(station) or track.is_empty():
		return out
	var first := float(track.get("station_start", 0.0))
	var last := float(track.get("station_end", 0.0))
	var entry := {"name": Fmt.station(station), "where": String(track.get("name", "")),
		"run": station_asked.emit.bind(String(track.get("alignment_id", "")), station)}
	if station < first or station > last:
		entry["reason"] = tr("The track runs from %s to %s.") % [Fmt.station(first), Fmt.station(last)]
	out.append(entry)
	return out


func _choose(index: int) -> void:
	_at = index
	for k in _rows.size():
		_rows[k].current = k == index
	if index >= 0:
		_note.text = String(_entries[index].get("reason", tr("Enter takes it, Up and Down choose, Esc clears.")))
	elif _text.text.strip_edges().is_empty():
		_note.text = tr("Type a part of the name of a command, an object or a stop, or a chainage such as km 6.363.")
	else:
		_note.text = tr("Nothing is called that.")


## Does what the result `index` stands for. One that is off stays in the list, and the line under it says why.
func take(index: int) -> void:
	if index < 0 or index >= _entries.size():
		return
	_choose(index)
	if _entries[index].has("reason"):
		return
	var run: Callable = _entries[index]["run"]
	close()
	run.call()


## Whether `key` is one of the field's own. Tab and F6 stay in it, and every other key goes on to the text.
func _on_key(key: InputEventKey) -> bool:
	match key.keycode:
		KEY_DOWN, KEY_UP:
			if not _entries.is_empty():
				_choose(posmod(_at + (1 if key.keycode == KEY_DOWN else -1), _entries.size()))
		KEY_ENTER, KEY_KP_ENTER:
			take(_at)
		KEY_ESCAPE:
			if _text.text.is_empty():
				close()
			else:
				_text.clear()
				refresh()
		KEY_TAB, KEY_F6:
			pass
		_:
			return false
	return true
