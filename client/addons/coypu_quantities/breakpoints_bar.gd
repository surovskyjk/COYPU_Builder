class_name BreakpointsBar
extends VBoxContainer
## The station-range breakpoints (T-214 B, contract 7): shown above the table while "station range" is among the grouping keys. It edits
## the breakpoints on one design track: a station typed through [NumberField] (in metres, shown through [Fmt]) and **Add**, or **At
## cursor**, the station the shared cursor last named on that track ([signal EventBus.station_hovered]). Each breakpoint is a chip that
## shows its station in km; pressing it removes it. The bar holds no state of its own: it shows [QuantitiesSession]'s breakpoints and
## emits [signal breakpoints_edited]; the editor keeps them per project in the user settings, never in the document.

## The user changed the breakpoints: `track` and its `stations`.
signal breakpoints_edited(track: String, stations: PackedFloat64Array)

const TRACK_W := 120.0
const FIELD_W := 96.0

var _session: QuantitiesSession
var _track := OptionButton.new()
var _field := NumberField.new()
var _add := Button.new()
var _at_cursor := Button.new()
var _chips := HFlowContainer.new()
var _hint := Label.new()
var _cursor_track := ""
var _cursor := NAN
var _filling := false


func _init() -> void:
	name = "Breakpoints"
	add_theme_constant_override(&"separation", 2)
	_build()


func _ready() -> void:
	if not EventBus.station_hovered.is_connected(_on_station_hovered):
		EventBus.station_hovered.connect(_on_station_hovered)


func _exit_tree() -> void:
	if EventBus.station_hovered.is_connected(_on_station_hovered):
		EventBus.station_hovered.disconnect(_on_station_hovered)


func setup(session: QuantitiesSession) -> void:
	_session = session
	session.breakpoints_changed.connect(refresh)
	session.result_changed.connect(func(_variant: String) -> void: refresh())
	EventBus.alignments_changed.connect(refresh)
	refresh()


func track_choice() -> OptionButton:
	return _track


func station_field() -> NumberField:
	return _field


func add_button() -> Button:
	return _add


func cursor_button() -> Button:
	return _at_cursor


## The chip of `station`, or null.
func chip(station: float) -> Button:
	for child: Node in _chips.get_children():
		var button := child as Button
		if button != null and is_equal_approx(float(button.get_meta(&"station", NAN)), station):
			return button
	return null


func chips() -> Array[Button]:
	var found: Array[Button] = []
	for child: Node in _chips.get_children():
		if child is Button:
			found.append(child as Button)
	return found


## The design the breakpoints lie on: the session's, else the first design listed.
func track() -> String:
	if _session != null and not _session.breakpoint_track().is_empty():
		return _session.breakpoint_track()
	var designs := _designs()
	return String(designs[0][0]) if not designs.is_empty() else ""


## The station the shared cursor last named on the bar's track, or NaN.
func cursor_station() -> float:
	return _cursor if _cursor_track == track() else NAN


func refresh() -> void:
	if _session == null:
		return
	visible = _session.uses_ranges()
	_filling = true
	var chosen := track()
	_track.clear()
	for entry: Array in _designs():
		_track.add_item(String(entry[1]))
		_track.set_item_metadata(_track.item_count - 1, String(entry[0]))
		_track.set_item_tooltip(_track.item_count - 1, String(entry[1]))
		if String(entry[0]) == chosen:
			_track.select(_track.item_count - 1)
	_filling = false
	_track.disabled = _track.item_count == 0
	for child: Node in _chips.get_children():
		_chips.remove_child(child)
		child.queue_free()
	var shown := _session.breakpoint_stations() if _session.breakpoint_track() == chosen else PackedFloat64Array()
	for station: float in shown:
		var button := Button.new()
		button.name = "Breakpoint_%d" % _chips.get_child_count()
		button.text = tr("%s ×") % Fmt.station(station)
		button.tooltip_text = tr("A range starts at %s: press to remove it") % Fmt.station(station, 6)
		button.set_meta(&"station", station)
		button.pressed.connect(remove_station.bind(station))
		_chips.add_child(button)
	_hint.visible = shown.is_empty()
	_refresh_buttons()


## Adds a breakpoint at `station` on the bar's track.
func add_station(station: float) -> void:
	var chosen := track()
	if chosen.is_empty() or not is_finite(station):
		return
	var stations := _session.breakpoint_stations().duplicate() if _session.breakpoint_track() == chosen else PackedFloat64Array()
	if not stations.has(station):
		stations.append(station)
	breakpoints_edited.emit(chosen, stations)


## Removes the breakpoint at `station`.
func remove_station(station: float) -> void:
	var stations := _session.breakpoint_stations().duplicate()
	var index := stations.find(station)
	if index >= 0:
		stations.remove_at(index)
	breakpoints_edited.emit(_session.breakpoint_track(), stations)


## Adds the typed station, as **Add** does. False when the field holds no number.
func add_typed() -> bool:
	if _field.text.strip_edges().is_empty() or not _field.is_valid():
		return false
	add_station(_field.value())
	_field.text = ""
	return true


## Adds the cursor's station, as **At cursor** does. False when the cursor has named no station on the track.
func add_at_cursor() -> bool:
	var station := cursor_station()
	if not is_finite(station):
		return false
	add_station(station)
	return true


## Chooses the design `id`: the breakpoints of another track are dropped.
func choose_track(id: String) -> void:
	if id == _session.breakpoint_track():
		return
	breakpoints_edited.emit(id, PackedFloat64Array())


func _designs() -> Array:
	var found: Array = []
	for entry: Dictionary in Session.alignments():
		if bool(entry.get("design", false)):
			found.append([String(entry.get("alignment_id", "")), String(entry.get("name", ""))])
	return found


func _refresh_buttons() -> void:
	_add.disabled = _track.item_count == 0
	_at_cursor.disabled = not is_finite(cursor_station())
	_at_cursor.tooltip_text = tr("Add a breakpoint at the station cursor: %s") % Fmt.station(cursor_station()) if is_finite(cursor_station()) \
		else tr("Add a breakpoint at the station cursor: point at the track in the profile or the view first")


func _on_station_hovered(alignment_id: String, station: float, _source: StringName) -> void:
	if not is_finite(station):
		return
	_cursor_track = alignment_id
	_cursor = station
	_refresh_buttons()


func _build() -> void:
	var top := HBoxContainer.new()
	top.name = "TrackRow"
	top.add_theme_constant_override(&"separation", 4)
	add_child(top)
	var caption := Label.new()
	caption.name = "Caption"
	caption.text = tr("Ranges on")
	caption.theme_type_variation = &"MutedLabel"
	top.add_child(caption)
	_track.name = "Track"
	_track.clip_text = true
	_track.fit_to_longest_item = false
	_track.custom_minimum_size.x = TRACK_W
	_track.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_track.tooltip_text = tr("The track the breakpoints split into station ranges")
	_track.item_selected.connect(func(index: int) -> void:
		if not _filling:
			choose_track(String(_track.get_item_metadata(index))))
	top.add_child(_track)
	var entry := HBoxContainer.new()
	entry.name = "EntryRow"
	entry.add_theme_constant_override(&"separation", 2)
	add_child(entry)
	_field.name = "Station"
	_field.display_decimals = 3
	_field.custom_minimum_size.x = FIELD_W
	_field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_field.placeholder_text = tr("Station [m]")
	_field.tooltip_text = tr("A station on the track, in metres, where a new range starts")
	_field.text_submitted.connect(func(_text: String) -> void: add_typed())
	entry.add_child(_field)
	_add.name = "Add"
	_add.text = tr("Add")
	_add.tooltip_text = tr("Add a breakpoint at the typed station")
	_add.pressed.connect(func() -> void: add_typed())
	entry.add_child(_add)
	_at_cursor.name = "AtCursor"
	_at_cursor.text = tr("At cursor")
	_at_cursor.pressed.connect(func() -> void: add_at_cursor())
	entry.add_child(_at_cursor)
	_chips.name = "Chips"
	_chips.add_theme_constant_override(&"h_separation", 2)
	_chips.add_theme_constant_override(&"v_separation", 2)
	add_child(_chips)
	_hint.name = "Hint"
	_hint.text = tr("No breakpoints: each record keeps its own range")
	_hint.theme_type_variation = &"MutedLabel"
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_hint)
	_refresh_buttons()
