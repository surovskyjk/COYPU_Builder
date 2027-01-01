class_name SectionRegionsPanel
extends VBoxContainer
## The section regions of a design (T-180, contract 3): one block per region of `design.get`'s `section_regions`, with its range, its
## section, the alignment bound to each role the section names, and its transition length. "Add region", "Split at cursor", "Merge with
## next" and "Delete" each send the whole new list with `section.assign`, one history entry; so does a change of a section, a binding or a
## transition. The `other_track` role offers the design's derived tracks (those whose `design.get` names this design as their reference).
##
## The target picker (T-260, contract 3) offers by name what `section.targets` lists ([method set_targets]): a role, every alignment
## after the derived tracks; a line the section's points follow (its `point_targets` and `level_targets`), every alignment and every
## source with lines; and the region's "Daylight to", the terrain stack, a terrain source or another design's finished surface.
##
## The list edits are plain list operations on the backend's own regions ([method split], [method merge], [method removed],
## [method added]): the stations come from the regions and the cursor, never from geometry. The backend checks the result, and a refusal
## leaves the regions as they were and shows its sentence.
##
## T-321: "Parameters" opens the region's parameters in their groups ([RegionParameters]). A parameter comes from the section, has one value
## along the region (`parameter_overrides`), or a table of stations and values (`parameter_profiles`), never two of them; each change is
## sent with the whole list as every other edit is. The panel reads what the rows show: the values of the section's file
## (`section.get_text`) and the values the backend works out at the cursor's station, or at the region's start (`corridor.section`).
##
## No command is built from an old list. An edit is a change to make, applied to the regions the document holds then: it waits while another
## edit is under way and while the regions are read again after a change of the document ([method mark_stale], [method refresh]), and finds
## its region by its extent and its section, not by its place. Where that region is gone, it says so and sends nothing.
##
## An edit or a refresh that leaves the regions' extents, sections and lines as they were changes only the rows it touches.
##
## [param request] is a Callable `(method, params) -> IpcEnvelope` (a coroutine): `Backend.request` in the application.

## A region was chosen: the parameter form shows its section.
signal region_selected(index: int)
## The graph of a table was clicked: the controller moves the shared cursor there.
signal station_picked(station: float)
## `section.assign` answered (`envelope`): the controller reads the design again.
signal assigned(envelope: IpcEnvelope)
## An edit ended or the regions were read again: the next edit may go.
signal _turn()

## The role a double-track section binds to the other track: a key of `bindings`, never shown (its caption is "Other track").
const OTHER_TRACK_ROLE := "other_track"
const MIN_LENGTH_M := 1.0
const CURSOR_SOURCE := &"section_regions"
## A target picker's width: it lists every alignment, and a long name is cut with an ellipsis rather than widening the Inspector.
const PICKER_W := 140.0
## How many stations' values are kept until the regions change.
const KEPT_STATIONS := 40
## How the spacing before the cursor is looked at when the beds are split there: every so many metres, in at most so many steps.
const SPACING_STEP_M := 50.0
const SPACING_STEPS := 24
## The `at` of an edit whose asker says a refusal itself.
const QUIET: Array = [-1, ""]
## The answer of an edit that leaves no region: an empty array says that nothing changes.
const NONE_LEFT: Array = [null]

var _request := Callable()
var _design_id := ""
var _regions: Array = []
var _sections: Array = []
var _derived: Array = []
var _targets: Dictionary = {}  # the `section.targets` reply: alignments, lines and surfaces
var _range := Vector2.ZERO
var _ends := PackedFloat64Array()  # the design's first and last station in 64 bits, where the editor gave them
var _cursor := NAN
var _selected := 0
var _list: VBoxContainer
var _error: Label
var _notes: Label
var _add: Button
var _sending := false
var _sent: Array = []
## `{regions: {index: open}, groups, open, search}`: what is open in the regions' parameters ([method set_state]).
var _state: Dictionary = {}
var _texts: Dictionary = {}  # section reference -> parameter -> its row of `section.get_text`; empty while it is read
var _curves: Array = []
var _at: Dictionary = {}  # station -> `corridor.section`'s `parameters` there and the radius; empty where it could not be read
var _at_generation := 0
var _reading_station := false
var _stale := 0  # how many reads of the regions are under way since the document changed
var _revision := 0  # the document revision of the regions held
var _drawn: Array = []  # what the rows were made from: see _structure
var _drawn_regions: Array = []
var _refused_at: Array = []  # [region index, parameter] of the last edit, until it is stored
var _change := ChangeAlongDialog.new()
var _change_key: Array = []  # the region the dialog is open for
var _change_parameter := ""


func _init() -> void:
	name = "SectionRegionsPanel"
	add_theme_constant_override(&"separation", 4)
	var head := HBoxContainer.new()
	head.name = "Head"
	var title := Label.new()
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Section regions")
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(title)
	_add = Button.new()
	_add.name = "AddRegion"
	_add.text = tr("Add region")
	_add.tooltip_text = tr("Add a region after the last one, to the design's end; with none, one over the whole design.")
	_add.pressed.connect(func() -> void: add_region())
	head.add_child(_add)
	add_child(head)
	_list = VBoxContainer.new()
	_list.name = "Regions"
	_list.add_theme_constant_override(&"separation", 6)
	add_child(_list)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)
	_notes = Label.new()
	_notes.name = "Notes"
	_notes.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_notes.theme_type_variation = ThemeText.WARNING
	_notes.visible = false
	add_child(_notes)
	add_child(_change)


func set_request(request: Callable) -> void:
	_request = request


## Shows the regions of `design_id`: `regions` as `design.get` gives them, `sections` the rows of `section.list`, `derived` the design's
## derived tracks (`{id, name}` each), `station_range` the design's first and last station, `cursor` the shared cursor's station (NaN: none).
func show_regions(design_id: String, regions: Array, sections: Array, derived: Array, station_range: Vector2, cursor: float = NAN,
		revision_now: int = 0) -> void:
	if design_id != _design_id:
		_show_notes([])
		_revision = 0
	_design_id = design_id
	_revision = maxi(_revision, revision_now)
	_sections = sections
	_derived = derived
	_range = station_range
	_cursor = cursor
	_take_regions(regions)  # the sections may have changed with them
	_show_rows()
	set_cursor(cursor)


## The document changed: no edit is sent before [method refresh] or [method refresh_failed] says what the regions are now.
func mark_stale() -> void:
	_stale += 1


## The regions as `design.get` gives them (`result`) after [method mark_stale]. An answer older than an edit's reply is left out.
func refresh(result: Dictionary) -> void:
	var revision := int(result.get("revision", 0))
	if revision == 0 or revision >= _revision:
		_revision = revision
		_take_regions(result.get("section_regions", []))
		set_curves(curves_of(result))
		_show_rows()
	refresh_failed()


func refresh_failed() -> void:
	_stale = maxi(_stale - 1, 0)
	_turn.emit()


## The document revision of the regions held.
func revision() -> int:
	return _revision


## Whether every region's section is one the panel was given: a new one needs [method show_regions] with the list that names it.
func knows(regions: Array) -> bool:
	return regions.all(func(region: Dictionary) -> bool:
		return _sections.any(func(row: Dictionary) -> bool: return String(row.get("section_ref", "")) == String(region.get("section_ref", ""))))


func _take_regions(regions: Array) -> void:
	if regions != _regions:
		_drop_refusal()  # its cause may have gone with the change
	_regions = regions.duplicate(true)
	_selected = clampi(_selected, 0, maxi(_regions.size() - 1, 0))
	_forget_stations()  # the values follow the edit
	if _change.visible and not _change_key.is_empty():
		var index := _index_of(_regions, _change_key)
		if index >= 0:
			_change.set_points(Array(SectionValues.profiles_of(_regions[index]).get(_change_parameter, [])))


## The design's first and last station as the project holds them: `station_range` is a `Vector2`, whose 32 bits can lie past the
## design's end (F464).
func set_ends(ends: PackedFloat64Array) -> void:
	_ends = ends


func set_cursor(station: float) -> void:
	_cursor = station
	for index in _regions.size():
		var block := parameters_node(index)
		if block != null:
			block.set_cursor(station)
	_give_all_station_values()
	_read_stations()


## The design's curves, shaded in the graphs: `{ts_m, sc_m, cs_m, st_m, radius}` each ([method curves_of]).
func set_curves(curves: Array) -> void:
	_curves = curves


## The curves of a `design.get` reply: each vertex with a radius, its stations from `pi_info`.
static func curves_of(design: Dictionary) -> Array:
	var out: Array = []
	var pis: Array = design.get("pis", [])
	for info: Dictionary in design.get("pi_info", []):
		var index := int(info.get("index", -1))
		if index >= 0 and index < pis.size() and (pis[index] as Dictionary).get("radius") != null and float(info["st_m"]) > float(info["ts_m"]):
			out.append({"ts_m": float(info["ts_m"]), "sc_m": float(info["sc_m"]), "cs_m": float(info["cs_m"]), "st_m": float(info["st_m"]),
				"radius": absf(float((pis[index] as Dictionary)["radius"]))})
	return out


func change_dialog() -> ChangeAlongDialog:
	return _change


## The parameter the dialog *Change from here to there* is open for, or "".
func change_parameter() -> String:
	return _change_parameter if _change.visible else ""


func _parameters_block(index: int, section_ref: String, names: Array) -> RegionParameters:
	_read_text(section_ref)
	var block := RegionParameters.new()
	block.edit_table = func(parameter: String, op: Callable, quiet: bool) -> IpcEnvelope: return await _edit_table(_key(index), parameter, op, quiet)
	block.show_region(_regions[index], names, sources_of(section_ref), _texts.get(section_ref, {}), _state, _curves, _cursor)
	block.value_set.connect(func(parameter: String, text: String) -> void: set_override(index, parameter, text))
	block.hold_wanted.connect(func(parameter: String) -> void: hold_value(index, parameter))
	block.table_wanted.connect(func(parameter: String) -> void: begin_table(index, parameter))
	block.turn_wanted.connect(func(over_m: float) -> void: turn_beds(index, over_m))
	block.change_wanted.connect(open_change.bind(index))
	block.station_picked.connect(func(station: float) -> void: station_picked.emit(station))
	_give_station_values(index, block)
	return block


## Coroutine. Reads the values of the section's file once, then draws the open rows again with them.
func _read_text(section_ref: String) -> void:
	if _texts.has(section_ref) or section_ref.is_empty():
		return
	_texts[section_ref] = {}
	var envelope: IpcEnvelope = await _send("section.get_text", {"section_ref": section_ref})
	if not is_instance_valid(self) or envelope == null or envelope.type != "res":
		return
	for row: Dictionary in envelope.result.get("parameters", []):
		(_texts[section_ref] as Dictionary)[String(row.get("name", ""))] = row
	if not (_texts[section_ref] as Dictionary).is_empty():
		_draw_rows()  # what a row is follows from its section's text


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	return await request.call(method, params)


## The region the station lies in: a region's end belongs to the next one that starts there.
func _region_at(station: float) -> int:
	var found := -1
	for index in _regions.size():
		if station >= float((_regions[index] as Dictionary)["station_from"]) and station <= float((_regions[index] as Dictionary)["station_to"]):
			found = index
	return found


## The station whose values region `index`'s rows show: the cursor's, or the region's start while the cursor is elsewhere, behind the
## length over which the section before blends into this one.
func _reference_station(index: int) -> float:
	if not is_nan(_cursor) and _region_at(_cursor) == index:
		return _cursor
	var region: Dictionary = _regions[index]
	return minf(float(region["station_from"]) + float(region.get("transition_m", 0.0)), float(region["station_to"]))


func _forget_stations() -> void:
	_at.clear()
	_at_generation += 1


## Coroutine. The backend's values at `station`, with the curve's radius there ([constant BedGlance.RADIUS]); empty when they cannot be read.
func _values_at(station: float) -> Dictionary:
	if _at.has(station):
		return _at[station]
	var generation := _at_generation
	var envelope: IpcEnvelope = await _send("corridor.section", {"design_id": _design_id, "station": station})
	if not is_instance_valid(self) or envelope == null or envelope.type != "res":
		return {}
	var values: Dictionary = (envelope.result.get("parameters", {}) as Dictionary).duplicate()
	values[BedGlance.RADIUS] = float(envelope.result.get("curve_radius_m", 0.0))
	if generation == _at_generation:
		if _at.size() >= KEPT_STATIONS:
			_at.clear()
		_at[station] = values
	return values


## Coroutine. Reads the values the open rows show, one request at a time: while the cursor moves on, only its newest station is read.
func _read_stations() -> void:
	if _reading_station:
		return
	_reading_station = true
	while is_instance_valid(self):
		var wanted := NAN
		for index in _regions.size():
			if parameters_node(index) != null and not _at.has(_reference_station(index)):
				wanted = _reference_station(index)
				break
		if is_nan(wanted):
			break
		var generation := _at_generation
		var values: Dictionary = await _values_at(wanted)
		if not is_instance_valid(self):
			return
		if generation == _at_generation:
			_at[wanted] = values  # empty: not read, and not asked for again before the regions change
		_give_all_station_values()
	_reading_station = false


func _give_all_station_values() -> void:
	for index in _regions.size():
		_give_station_values(index, parameters_node(index))


func _give_station_values(index: int, block: RegionParameters) -> void:
	if block == null:
		return
	var station := _reference_station(index)
	var state := BedGlance.State.KNOWN
	if not _at.has(station):
		state = BedGlance.State.READING
	elif (_at[station] as Dictionary).is_empty():
		state = BedGlance.State.FAILED
	elif is_nan(_cursor) or station != _cursor:
		state = BedGlance.State.OUTSIDE
	block.set_station_values(_at.get(station, {}), state)


## Coroutine. The value region `index`'s `parameter` has at `station`, as an expression: its table's, its one value, or what the backend
## works out there; "" when that cannot be read.
func _value_text_at(key: Array, parameter: String, station: float) -> String:
	await _settled()
	var index := _index_of(_regions, key)
	if index < 0:
		return ""
	var region: Dictionary = _regions[index]
	var held: Dictionary = (_texts.get(String(region.get("section_ref", "")), {}) as Dictionary).get(parameter, {})
	var said := ChangeAlong.said_at(Array(SectionValues.profiles_of(region).get(parameter, [])), station, String(held.get("unit", "")))
	if not said.is_empty():
		return said
	var own := String(SectionValues.overrides_of(region).get(parameter, ""))
	if not own.is_empty() and not is_nan(SectionValues.number_of(own)):
		return own
	# Where the section before still blends into this one, the region's own value is the one behind the blend.
	var pure := minf(float(key[0]) + float(region.get("transition_m", 0.0)), float(key[1]))
	return RegionParameters.section_value(held, parameter, await _values_at(maxf(station, pure)))


## Coroutine. Opens *Change from here to there* for region `index`'s `parameter`, from the cursor on.
func open_change(parameter: String, index: int) -> void:
	var key := _key(index)
	await _settled()
	index = _index_of(_regions, key)
	var block := parameters_node(index) if index >= 0 else null
	if block == null:
		return
	(_state["open"] as Dictionary)[parameter] = true
	_change_key = key
	_change_parameter = parameter
	await _change.open(parameter, block.points_of(parameter), block.unit_of(parameter), float(key[0]), float(key[1]),
		_cursor if _region_at(_cursor) == index else NAN, _curves,
		func(station: float) -> String: return await _value_text_at(key, parameter, station),
		func(op: Callable) -> IpcEnvelope: return await _edit_table(key, parameter, op, true))


## The choices of the target picker: a `section.targets` reply (T-260). Shown at the next [method show_regions].
func set_targets(targets: Dictionary) -> void:
	_targets = targets


func regions() -> Array:
	return _regions


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and _list != null:
		for index in _regions.size():
			_mark_pick(_list.get_node_or_null("Region%d/Head/Pick" % index) as Button, index == _selected)


## The regions drawn hold `region`'s pick pressed and coloured.
static func _mark_pick(pick: Button, on: bool) -> void:
	if pick == null:
		return
	pick.set_pressed_no_signal(on)
	for colour: StringName in [&"font_color", &"font_pressed_color"]:
		if on:
			pick.add_theme_color_override(colour, CoypuLook.of(pick, &"accent"))
		else:
			pick.remove_theme_color_override(colour)


func selected() -> int:
	return _selected if not _regions.is_empty() else -1


## The regions of the last `section.assign` this panel sent: what the tests read.
func last_sent() -> Array:
	return _sent


func error_text() -> String:
	return _error.text if _error.visible else ""


func select(index: int) -> void:
	if index < 0 or index >= _regions.size():
		return
	_selected = index
	for held in _regions.size():
		_mark_pick(_list.get_node_or_null("Region%d/Head/Pick" % held) as Button, held == index)
	region_selected.emit(index)


## The section name `section.list` gives for `section_ref`, else a short form of the reference.
func section_name(section_ref: String) -> String:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return String(row.get("title", "")) if not String(row.get("title", "")).is_empty() else String(row.get("name", ""))
	return section_ref.left(8)


func _roles_of(section_ref: String) -> Array:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return row.get("roles", [])
	return []


## The parameter names of the section `section_ref`, in its file's order (`section.list`).
func parameters_of(section_ref: String) -> Array:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return row.get("parameters", [])
	return []


## Where the parameters of the section `section_ref` come from (T-266): `section.list`'s `sources`, by parameter name, each
## `{ref, typical, note}`.
func sources_of(section_ref: String) -> Dictionary:
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) == section_ref:
			return row.get("sources", {})
	return {}


## `regions` with region `index`'s override of `parameter` set to the expression `text`; an empty (blank) text removes the override, so
## the region inherits the section's own value. Its table goes either way. Empty when `index` names no region.
static func with_override(regions: Array, index: int, parameter: String, text: String) -> Array:
	return SectionValues.with_parameter(regions, index, parameter, text)


## Opens or closes region `index`'s parameters.
func set_overrides_open(index: int, open: bool) -> void:
	_overrides_open()[index] = open
	_draw_rows()


## What is open and searched in the regions' parameters, by design: kept by the controller across the Inspector's rebuilds.
func set_state(state: Dictionary) -> void:
	_state = state


func _overrides_open() -> Dictionary:
	if not _state.has("regions"):
		_state["regions"] = {}
	return _state["regions"]


## The parameters of region `index`, or null while they are closed.
func parameters_node(index: int) -> RegionParameters:
	return _list.get_node_or_null("Region%d/Overrides" % index) as RegionParameters


## The field of region `index`'s override of `parameter`, or null while its parameters are closed or the parameter has a table.
func override_field(index: int, parameter: String) -> LineEdit:
	var block := parameters_node(index)
	var row := block.row(parameter) if block != null else null
	return row.get_node_or_null("Row/Expression") as LineEdit if row != null else null


# --- the edits -------------------------------------------------------------------------------------------------------

## What a region is held by while an edit waits: its extent and its section.
func _key(index: int) -> Array:
	if index < 0 or index >= _regions.size():
		return []
	var region: Dictionary = _regions[index]
	return [float(region["station_from"]), float(region["station_to"]), String(region.get("section_ref", ""))]


static func _index_of(regions: Array, key: Array) -> int:
	for index in regions.size():
		var region: Dictionary = regions[index]
		if key == [float(region["station_from"]), float(region["station_to"]), String(region.get("section_ref", ""))]:
			return index
	return -1


static func _gone_text(key: Array) -> String:
	if key.is_empty():
		return TranslationServer.translate("This region is not there any more: nothing was changed.")
	return TranslationServer.translate("The region from %s to %s was cut, moved or given another section: nothing was changed.") % [
		Fmt.station(float(key[0])), Fmt.station(float(key[1]))]


## Coroutine. Waits until no edit is under way and the regions held are the document's.
func _settled() -> void:
	while _sending or _stale > 0:
		await _turn


## Coroutine. One edit: `op` makes the new regions from the document's present ones, `(regions: Array) -> Variant`: an array, empty when
## nothing is to change, or the sentence that says why not. `at` is the region and the parameter the edit is about, whose row shows a
## refusal too. Gives the reply, or null when nothing was sent.
func _edit(op: Callable, at: Array = []) -> IpcEnvelope:
	if _design_id.is_empty():
		return null
	await _settled()
	_sending = true
	await _read_present()
	if not is_instance_valid(self):
		return null
	var next: Variant = op.call(_regions.duplicate(true))
	if not next is String and not (next as Array).is_empty():
		return await _assign(next, at)
	_sending = false
	var refused: IpcEnvelope = null
	if next is String:
		refused = IpcEnvelope.new()
		refused.type = "err"
		refused.error = {"code": "E_CLIENT", "message": next}
		_refuse(String(next), at)
	_turn.emit()
	return refused


## Coroutine. Takes the regions the document has now: an undo sent just before may have changed them, and its event is still on its way.
func _read_present() -> void:
	var got: IpcEnvelope = await _send("design.get", {"design_id": _design_id})
	if not is_instance_valid(self) or got == null or got.type != "res" or not got.result.get("section_regions") is Array:
		return
	if int(got.result.get("revision", 0)) >= _revision and got.result["section_regions"] != _regions:
		_take_regions(got.result["section_regions"])
		_show_rows.call_deferred()


func _edit_region(index: int, op: Callable, at: Array = []) -> IpcEnvelope:
	var key := _key(index)
	return await _edit(func(regions: Array) -> Variant:
		var found := _index_of(regions, key)
		return op.call(regions, found) if found >= 0 else _gone_text(key), at)


## Coroutine. Sets region `index`'s override of `parameter` to `text` (blank: the section's own), as the field does.
func set_override(index: int, parameter: String, text: String) -> IpcEnvelope:
	return await _edit_region(index, func(regions: Array, at: int) -> Variant: return _changed(regions, at, parameter, text, []), [index, parameter])


## Coroutine. Gives region `index`'s `parameter` the table `points` (`{station, value}` each), as its editor does.
func set_points(index: int, parameter: String, points: Array) -> IpcEnvelope:
	return await _edit_region(index, func(regions: Array, at: int) -> Variant: return _changed(regions, at, parameter, "", points), [index, parameter])


## Coroutine. Applies `op` to the table the region `key` holds for `parameter` ([member ProfileEditor.submit]). `quiet`: who asks says a
## refusal itself.
func _edit_table(key: Array, parameter: String, op: Callable, quiet: bool) -> IpcEnvelope:
	return await _edit(func(regions: Array) -> Variant:
		var found := _index_of(regions, key)
		if found < 0:
			return _gone_text(key)
		var made: Variant = op.call(Array(SectionValues.profiles_of(regions[found]).get(parameter, [])))
		if made is String:
			return made
		if made == null:
			return tr("This point is not in the table any more: nothing was changed.")
		return _changed(regions, found, parameter, "", made), QUIET if quiet else [_index_of(_regions, key), parameter])


## The regions with the one parameter changed, or none where it holds that already.
static func _changed(regions: Array, index: int, parameter: String, text: String, points: Array) -> Array:
	var next := SectionValues.with_parameter(regions, index, parameter, text, points)
	return [] if next.is_empty() or _same(next[index], regions[index]) else next


static func _same(a: Dictionary, b: Dictionary) -> bool:
	return SectionValues.overrides_of(a) == SectionValues.overrides_of(b) and SectionValues.profiles_of(a) == SectionValues.profiles_of(b)


## Coroutine. Region `index`'s `parameter` keeps along the region the value it has at the cursor, or at the region's start.
func hold_value(index: int, parameter: String) -> void:
	var text := await _value_text_at(_key(index), parameter, _reference_station(index))
	if text.is_empty():
		_refuse(_unread_text(), [index, parameter])
	else:
		await set_override(index, parameter, text)


## Coroutine. Region `index`'s `parameter` gets a table: one point at the cursor, or at the region's start, with the value it has there.
func begin_table(index: int, parameter: String) -> void:
	var station := _reference_station(index)
	var region: Dictionary = _regions[index]
	station = clampf(roundf(station), float(region["station_from"]), float(region["station_to"])) if station == _cursor else float(region["station_from"])
	var key := _key(index)
	var text := await _value_text_at(key, parameter, station)
	if text.is_empty():
		_refuse(_unread_text(), [index, parameter])
	else:
		await _edit_table(key, parameter, func(_points: Array) -> Variant: return [{"station": station, "value": text}], false)


static func _unread_text() -> String:
	return TranslationServer.translate("The value at this station could not be read: nothing was changed. Type it instead.")


## Coroutine. Splits the ballast beds of region `index` from the cursor on over `over_m` metres, or joins them where they are apart there.
## Before the cursor they stay as they are: where the section's own rule does not give one value up to there, a table of two points cannot
## say it, and the sentence offers the other ways.
func turn_beds(index: int, over_m: float) -> void:
	const PARAMETER := SectionParameterGroups.BED_SPLIT
	var key := _key(index)
	var cursor := _cursor
	var from := float(key[0])
	var start := clampf(roundf(cursor), from, float(key[1]))
	var now := await _value_text_at(key, PARAMETER, start)
	index = _index_of(_regions, key)
	var at := [index, PARAMETER]
	if now.is_empty() or index < 0:
		_refuse(_unread_text() if index >= 0 else _gone_text(key), at)
		return
	var region: Dictionary = _regions[index]
	if not SectionValues.profiles_of(region).has(PARAMETER) and not SectionValues.overrides_of(region).has(PARAMETER):
		for first in await _spacing_stations(region, minf(from + float(region.get("transition_m", 0.0)), start), start):
			var before := await _value_text_at(key, PARAMETER, first)
			if not before.is_empty() and absf(SectionValues.number_of(before) - SectionValues.number_of(now)) <= ChangeAlong.EPS:
				continue
			_refuse(tr("Up to the cursor the spacing gives no single state: %s apart at %s and %s at %s. Choose One bed or Two beds first, or make the table with Changes along the track.") % [
				_per_cent(before), Fmt.station(first), _per_cent(now), Fmt.station(start)] if not before.is_empty() else _unread_text(), at)
			return
	var to := BedGlance.ONE if SectionValues.number_of(now) >= 0.5 else BedGlance.TWO
	await _edit_table(key, PARAMETER, func(points: Array) -> Variant: return ChangeAlong.turned(points, start, now, to, over_m, float(key[1])), false)


## Coroutine. The stations from `first` to `last` where the spacing of the two tracks is looked at: evenly along, and where the curves of
## either track or a spacing set for a part of the second one begin, end and have their middle.
func _spacing_stations(region: Dictionary, first: float, last: float) -> Array[float]:
	var found := {first: true}
	var steps := clampi(ceili((last - first) / SPACING_STEP_M), 1, SPACING_STEPS)
	for step in steps:
		found[first + (last - first) * step / steps] = true
	var parts := _curves.duplicate()
	var bound := String((region.get("bindings", {}) as Dictionary).get(OTHER_TRACK_ROLE, ""))
	if not bound.is_empty():
		var other: IpcEnvelope = await _send("design.get", {"design_id": bound})
		if other != null and other.type == "res":
			parts.append_array(curves_of(other.result))
			var derived: Variant = other.result.get("derived")
			var rule: Variant = (derived as Dictionary).get("rule") if derived is Dictionary else null
			for set_part: Dictionary in (rule as Dictionary).get("overrides", []) if rule is Dictionary else []:
				parts.append({"ts_m": set_part["station_from"], "st_m": set_part["station_to"]})
	for part: Dictionary in parts:
		for station: float in [float(part["ts_m"]), (float(part["ts_m"]) + float(part["st_m"])) * 0.5, float(part["st_m"])]:
			if station > first and station < last:
				found[station] = true
	var out: Array[float] = []
	out.assign(found.keys())
	out.sort()
	return out


static func _per_cent(split: String) -> String:
	return "%s %%" % Fmt.number(SectionValues.number_of(split) * 100.0, 0)


## The names of the lines the section's points follow (its point and level targets), sorted, without its roles (T-260).
func _lines_of(section_ref: String) -> Array:
	var names: Array = []
	var roles := _roles_of(section_ref)
	for row: Dictionary in _sections:
		if String(row.get("section_ref", "")) != section_ref:
			continue
		for key: String in ["point_targets", "level_targets"]:
			for name: Variant in row.get(key, []):
				if not names.has(String(name)) and not roles.has(String(name)):
					names.append(String(name))
	names.sort()
	return names


## `regions` with region `index` split at `station` into two of the same content; the second starts with no transition. Empty when the
## station does not lie inside the region by more than [constant MIN_LENGTH_M] on each side.
static func split(regions: Array, index: int, station: float) -> Array:
	if index < 0 or index >= regions.size() or is_nan(station):
		return []
	var region: Dictionary = regions[index]
	if station <= float(region["station_from"]) + MIN_LENGTH_M or station >= float(region["station_to"]) - MIN_LENGTH_M:
		return []
	var first := region.duplicate(true)
	var second := region.duplicate(true)
	first["station_to"] = station
	second["station_from"] = station
	second["transition_m"] = 0.0
	var out := regions.duplicate(true)
	out[index] = first
	out.insert(index + 1, second)
	return out


## `regions` with region `index` and the next one as one region: the first's content over both ranges. Empty when there is no next.
static func merge(regions: Array, index: int) -> Array:
	if index < 0 or index + 1 >= regions.size():
		return []
	var out := regions.duplicate(true)
	var joined: Dictionary = out[index]
	joined["station_to"] = float((out[index + 1] as Dictionary)["station_to"])
	out.remove_at(index + 1)
	return out


static func removed(regions: Array, index: int) -> Array:
	var out := regions.duplicate(true)
	if index >= 0 and index < out.size():
		out.remove_at(index)
	return out


## `regions` with a region of `section_ref` added after the last, to `station_end`; with none, from `station_start`. Empty when the last
## region already reaches the end.
static func added(regions: Array, section_ref: String, station_start: float, station_end: float) -> Array:
	var start := station_start
	if not regions.is_empty():
		start = float((regions[regions.size() - 1] as Dictionary)["station_to"])
	if station_end - start < MIN_LENGTH_M:
		return []
	var out := regions.duplicate(true)
	out.append({"station_from": start, "station_to": station_end, "section_ref": section_ref, "bindings": {}, "parameter_overrides": {},
		"transition_m": 0.0})
	return out


## Coroutine. Adds a region with the first section of the design's mode, or of the region before.
func add_region() -> void:
	await _edit(func(regions: Array) -> Variant:
		var section_ref := ""
		if not regions.is_empty():
			section_ref = String((regions[regions.size() - 1] as Dictionary).get("section_ref", ""))
		elif not _sections.is_empty():
			section_ref = String((_sections[0] as Dictionary).get("section_ref", ""))
		var exact := _ends.size() == 2
		var next := added(regions, section_ref, _ends[0] if exact else float(_range.x), _ends[1] if exact else float(_range.y))
		return next if not next.is_empty() else tr("The regions reach the design's end: split one at the cursor to add another."))


func split_at_cursor(index: int) -> void:
	var cursor := _cursor
	await _edit_region(index, func(regions: Array, at: int) -> Variant:
		var next := split(regions, at, cursor)
		return next if not next.is_empty() else tr("Put the cursor inside this region first: hover the profile or step the cross-section to the station."))


func merge_with_next(index: int) -> void:
	await _edit_region(index, func(regions: Array, at: int) -> Variant: return merge(regions, at))


func delete_region(index: int) -> void:
	await _edit_region(index, func(regions: Array, at: int) -> Variant: return removed(regions, at) if regions.size() > 1 else NONE_LEFT)


## Coroutine. Sends `regions` as the design's regions (`section.assign`) after the edits before it. A refusal shows its sentence and keeps
## the regions shown; `at` is the region and the parameter the edit was about, whose row shows it too.
func assign(regions: Array, at: Array = []) -> IpcEnvelope:
	return await _edit(func(_now: Array) -> Variant: return regions if not regions.is_empty() else NONE_LEFT, at)


func _assign(regions: Array, at: Array) -> IpcEnvelope:
	if regions == NONE_LEFT:
		regions = []
	_sending = true
	_refused_at = at
	_sent = regions
	var envelope: IpcEnvelope = await _send("section.assign", {"design_id": _design_id, "regions": regions})
	if not is_instance_valid(self):
		return envelope
	if envelope != null and envelope.type == "res":
		_error.visible = false
		var refused := parameters_node(int(_refused_at[0])) if not _refused_at.is_empty() else null
		if refused != null:
			refused.show_error(String(_refused_at[1]), "")
		_refused_at = []
		_show_notes(envelope.result.get("notes", []))
		_revision = maxi(_revision, int(envelope.result.get("revision", 0)))
		_take_regions(envelope.result.get("regions", regions))
		# Deferred: the edit may have come from a control of the rows, whose signal can still be on the stack.
		_show_rows.call_deferred()
	elif envelope != null:
		_refuse(Messages.of_error(envelope.error), at)
	_sending = false
	assigned.emit(envelope)
	_turn.emit()
	return envelope


## Says why an edit was not stored, in the panel's own line and under the row it was about, which shows again what the region holds.
## An edit of the region itself has no row: all rows are drawn again, so that no picker shows the choice that was refused.
func _refuse(sentence: String, at: Array) -> void:
	if at == QUIET:
		return
	_show_error(sentence)
	_refused_at = at
	if at.is_empty():
		_draw_rows.call_deferred()
	else:
		_show_refusal.call_deferred()


func _drop_refusal() -> void:
	_error.visible = false
	var block := parameters_node(int(_refused_at[0])) if not _refused_at.is_empty() else null
	if block != null:
		block.show_error(String(_refused_at[1]), "")
	_refused_at = []


func _show_refusal() -> void:
	if _refused_at.is_empty() or not _error.visible:
		return
	var block := parameters_node(int(_refused_at[0]))
	if block != null:
		block.replace_row(String(_refused_at[1]))
		block.show_error(String(_refused_at[1]), _error.text)


## Says where a second track is missing or lies elsewhere than its section declares, as the assignment found it (T-317).
func _show_notes(notes: Array) -> void:
	_notes.text = Messages.ref_lines(notes)
	_notes.visible = not _notes.text.is_empty()


func notes_text() -> String:
	return _notes.text if _notes.visible else ""


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


## What the rows of the regions are made from, but for the parameters: while it stays, an edit changes only the rows of its parameters.
func _structure() -> Array:
	var out: Array = [_sections, _derived, _targets, _curves, _overrides_open().duplicate()]
	for region: Dictionary in _regions:
		out.append([region["station_from"], region["station_to"], region.get("section_ref"), region.get("bindings"), region.get("daylight_surface"),
			region.get("transition_m")])
	return out


## Shows the regions held: the rows an edit touched, or all of them where a region itself changed.
func _show_rows() -> void:
	if _drawn != _structure() or _list.get_child_count() == 0:
		_draw_rows()
		return
	for index in _regions.size():
		if _regions[index] == _drawn_regions[index]:
			continue
		var toggle := _list.get_node_or_null("Region%d/OverridesToggle" % index) as Button
		if toggle != null:
			_name_toggle(toggle, index)
		var block := parameters_node(index)
		if block != null:
			block.update_region(_regions[index])
	_drawn_regions = _regions.duplicate(true)
	_give_all_station_values()
	_read_stations()


func _name_toggle(toggle: Button, index: int) -> void:
	var region: Dictionary = _regions[index]
	var changed := SectionValues.overrides_of(region).size() + SectionValues.profiles_of(region).size()
	toggle.text = (tr("▾ Parameters (%s changed)") if bool(_overrides_open().get(index, false)) else tr("▸ Parameters (%s changed)")) % Fmt.count(changed)


## What is being typed in the rows drawn, by region: its parameters' fields and tables, and its transition's length.
func _drafts() -> Array:
	var out := []
	for index in _drawn_regions.size():
		var block := parameters_node(index)
		var held := {"region": _drawn_regions[index], "parameters": block.drafts() if block != null else {}, "length": ""}
		var length := _list.get_node_or_null("Region%d/Transition/Length" % index) as NumberField
		if length != null and length.text != String(length.get_meta(RegionParameters.STORED)):
			held["length"] = length.text
			held["focus"] = length.has_focus()
		if not (held["parameters"] as Dictionary).is_empty() or not String(held["length"]).is_empty():
			out.append(held)
	return out


## Gives what was typed back to the region that has the start of the one it was typed in.
func _restore_drafts(typed: Array) -> void:
	for held: Dictionary in typed:
		var from := float((held["region"] as Dictionary)["station_from"])
		for index in _regions.size():
			if from < float((_regions[index] as Dictionary)["station_from"]) or from >= float((_regions[index] as Dictionary)["station_to"]):
				continue
			if parameters_node(index) != null:
				parameters_node(index).restore_drafts(held["parameters"])
			if not String(held["length"]).is_empty():
				var length := _list.get_node("Region%d/Transition/Length" % index) as NumberField
				length.text = held["length"]
				length.text_changed.emit(length.text)
				if held["focus"] and length.is_visible_in_tree():
					length.grab_focus()
					length.caret_column = length.text.length()


func _draw_rows() -> void:
	var typed := _drafts()
	for child: Node in _list.get_children():
		_list.remove_child(child)
		child.free()
	_drawn = _structure()
	_drawn_regions = _regions.duplicate(true)
	if _regions.is_empty():
		var none := Label.new()
		none.name = "None"
		none.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		none.text = tr("No section region on this design. Add one to build its corridor.")
		_list.add_child(none)
		return
	for index in _regions.size():
		_list.add_child(_region_block(index, _regions[index]))
	_restore_drafts(typed)
	_show_refusal()
	_read_stations()


func _region_block(index: int, region: Dictionary) -> Control:
	var block := VBoxContainer.new()
	block.name = "Region%d" % index
	var head := HBoxContainer.new()
	head.name = "Head"
	var pick := Button.new()
	pick.name = "Pick"
	pick.flat = true
	pick.toggle_mode = true
	pick.text = tr("%s  %s – %s", "a section region: its number, its first and its last station") % [
		Fmt.count(index + 1), Fmt.station(float(region["station_from"])), Fmt.station(float(region["station_to"]))]
	pick.tooltip_text = tr("Show this region's section in the form below.")
	pick.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pick.alignment = HORIZONTAL_ALIGNMENT_LEFT
	_mark_pick(pick, index == _selected)
	pick.pressed.connect(select.bind(index))
	head.add_child(pick)
	block.add_child(head)
	var section := OptionButton.new()
	section.name = "Section"
	section.tooltip_text = tr("The section this region uses.")
	section.fit_to_longest_item = false
	section.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var current := String(region.get("section_ref", ""))
	var found := false
	for row: Dictionary in _sections:
		var ref: Variant = row.get("section_ref")
		if ref == null:
			continue
		DataText.add_item(section, section_name(String(ref)))
		section.set_item_metadata(section.item_count - 1, String(ref))
		if String(ref) == current:
			section.select(section.item_count - 1)
			found = true
	if not found:
		DataText.add_item(section, section_name(current))
		section.set_item_metadata(section.item_count - 1, current)
		section.select(section.item_count - 1)
	# T-268 (F376): a long section name is cut with an ellipsis rather than widening the Inspector; the tooltip names it whole.
	section.clip_text = true
	section.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	section.tooltip_text = "\n".join(PackedStringArray([section_name(current), tr("The section this region uses.")]))
	section.item_selected.connect(func(item: int) -> void: _set_field(index, "section_ref", String(section.get_item_metadata(item))))
	block.add_child(section)
	var bindings: Dictionary = region.get("bindings", {})
	for role: Variant in _roles_of(current):
		block.add_child(_binding_row(index, String(role), String(bindings.get(String(role), ""))))
	for line_name: Variant in _lines_of(current):
		block.add_child(_line_row(index, String(line_name), String(bindings.get(String(line_name), ""))))
	block.add_child(_daylight_row(index, String(region.get("daylight_surface", "stack"))))
	var names := parameters_of(current)
	if not names.is_empty():
		var open := bool(_overrides_open().get(index, false))
		var toggle := ParameterGroups.fold_button("OverridesToggle")
		_name_toggle(toggle, index)
		toggle.tooltip_text = tr("Give this region its own value of a section parameter, the same along the region or changing along the track.")
		toggle.pressed.connect(func() -> void: set_overrides_open.call_deferred(index, not open))  # the redraw frees this button
		block.add_child(toggle)
		if open:
			block.add_child(_parameters_block(index, current, names))
	var transition := HBoxContainer.new()
	transition.name = "Transition"
	var caption := Label.new()
	caption.text = tr("Transition")
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	transition.add_child(caption)
	var field := NumberField.new()
	field.name = "Length"
	field.minimum = 0.0
	field.custom_minimum_size = Vector2(72.0, 0.0)
	field.set_value(float(region.get("transition_m", 0.0)))
	field.tooltip_text = tr("Over this length at the region's start the section before blends into this one.")
	field.text_submitted.connect(func(_text: String) -> void: _commit_transition(index, field))
	field.set_meta(RegionParameters.STORED, field.text)
	ParameterGroups.when_left(field, func(_text: String) -> void: _commit_transition(index, field))
	transition.add_child(field)
	var unit := Label.new()
	unit.text = tr("m")
	transition.add_child(unit)
	block.add_child(transition)
	var actions := HFlowContainer.new()
	actions.name = "Actions"
	actions.add_child(_action(tr("Split at cursor"), tr("Split this region in two at the cursor's station."), split_at_cursor.bind(index)))
	var merge_button := _action(tr("Merge with next"), tr("Join this region and the next one: this region's section over both."),
		merge_with_next.bind(index))
	merge_button.disabled = index + 1 >= _regions.size()
	actions.add_child(merge_button)
	actions.add_child(_action(tr("Delete"), tr("Delete this region. Undo brings it back."), delete_region.bind(index)))
	block.add_child(actions)
	return block


## The caption of a binding role: "Other track" for the double-track role, else the role's key as the section file names it.
static func role_title(role: String) -> String:
	if role == OTHER_TRACK_ROLE:
		return TranslationServer.translate("Other track")
	return role


func _binding_row(index: int, role: String, bound: String) -> Control:
	var row := HBoxContainer.new()
	row.name = "Role_%s" % role
	var caption := Label.new()
	caption.text = role_title(role)
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(caption)
	var picker := OptionButton.new()
	picker.name = "Binding"
	picker.tooltip_text = tr("The track this role follows: one of the design's derived tracks, or any other alignment.")
	_narrow(picker)
	picker.add_item(tr("(none)"))
	picker.set_item_metadata(0, "")
	var found := bound.is_empty()
	var listed := {}
	for track: Dictionary in _derived:
		DataText.add_item(picker, String(track.get("name", "")))
		picker.set_item_metadata(picker.item_count - 1, String(track.get("id", "")))
		listed[String(track.get("id", ""))] = true
		if String(track.get("id", "")) == bound:
			picker.select(picker.item_count - 1)
			found = true
	for choice: Dictionary in _targets.get("alignments", []):
		var choice_id := String(choice.get("id", ""))
		if choice_id == _design_id or listed.has(choice_id):
			continue
		DataText.add_item(picker, String(choice.get("name", choice_id)))
		picker.set_item_metadata(picker.item_count - 1, choice_id)
		if choice_id == bound:
			picker.select(picker.item_count - 1)
			found = true
	if not found:
		picker.add_item(bound.left(8))
		picker.set_item_metadata(picker.item_count - 1, bound)
		picker.select(picker.item_count - 1)
	picker.item_selected.connect(func(item: int) -> void: _set_binding(index, role, String(picker.get_item_metadata(item))))
	row.add_child(picker)
	return row


## The row of a line a point follows (T-260): every alignment, then every source with lines, by name. Bound in the region's bindings.
func _line_row(index: int, line_name: String, bound: String) -> Control:
	var choices: Array = []
	for choice: Dictionary in _targets.get("alignments", []):
		if String(choice.get("id", "")) != _design_id:
			choices.append(choice)
	choices.append_array(_targets.get("lines", []))
	var row := _choice_row("Line_%s" % line_name, tr("Line “%s”") % line_name,
		tr("The line this name's points follow: an alignment, or a base map's or a GIS source's lines."), choices, bound, tr("(none)"))
	var picker := row.get_node("Choice") as OptionButton
	picker.item_selected.connect(func(item: int) -> void: _set_binding(index, line_name, String(picker.get_item_metadata(item))))
	return row


## The region's "Daylight to" row (T-260): the terrain stack, each terrain source, each other design's finished surface.
func _daylight_row(index: int, surface: String) -> Control:
	var choices: Array = []
	for choice: Dictionary in _targets.get("surfaces", []):
		var shown := choice.duplicate()
		if String(choice.get("id", "")) == "stack":
			shown["name"] = tr("Terrain (every source)")
		elif not bool(choice.get("built", true)):
			shown["name"] = tr("%s (not built yet)") % String(choice.get("name", ""))
		choices.append(shown)
	if choices.is_empty():
		choices.append({"id": "stack", "name": tr("Terrain (every source)")})
	var row := _choice_row("DaylightSurface", tr("Daylight to"),
		tr("The surface this region's slopes run to: the terrain, one terrain source, or another design's built corridor."), choices,
		surface, "")
	var picker := row.get_node("Choice") as OptionButton
	picker.item_selected.connect(func(item: int) -> void: _set_field(index, "daylight_surface", String(picker.get_item_metadata(item))))
	return row


## A caption and a picker of `choices` (`{id, name}` each), `bound` selected; `none` (when not empty) is a first item that names nothing.
## An id bound but not offered is kept as an item of its own, so the row shows what the region holds.
func _choice_row(node_name: String, caption_text: String, tip: String, choices: Array, bound: String, none: String) -> Control:
	var row := HBoxContainer.new()
	row.name = node_name
	var caption := Label.new()
	caption.text = caption_text
	caption.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(caption)
	var picker := OptionButton.new()
	picker.name = "Choice"
	picker.tooltip_text = tip
	_narrow(picker)
	var found := false
	if not none.is_empty():
		picker.add_item(none)
		picker.set_item_metadata(0, "")
		found = bound.is_empty()
	for choice: Dictionary in choices:
		var choice_id := String(choice.get("id", ""))
		DataText.add_item(picker, String(choice.get("name", choice_id)))
		picker.set_item_metadata(picker.item_count - 1, choice_id)
		if choice_id == bound:
			picker.select(picker.item_count - 1)
			found = true
	if not found:
		picker.add_item(bound.left(8))
		picker.set_item_metadata(picker.item_count - 1, bound)
		picker.select(picker.item_count - 1)
	row.add_child(picker)
	return row


## A target picker as wide as [constant PICKER_W] whatever it lists: not fitted to its longest item, its text cut with an ellipsis.
static func _narrow(picker: OptionButton) -> void:
	picker.fit_to_longest_item = false
	picker.clip_text = true
	picker.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	picker.custom_minimum_size = Vector2(PICKER_W, 0.0)


func _action(label: String, tip: String, call: Callable) -> Button:
	var button := Button.new()
	button.text = label
	button.tooltip_text = tip
	button.pressed.connect(func() -> void: call.call())
	return button


func _set_field(index: int, key: String, value: Variant) -> void:
	_edit_region(index, func(regions: Array, at: int) -> Variant:
		(regions[at] as Dictionary)[key] = value
		return regions)


func _set_binding(index: int, role: String, alignment_id: String) -> void:
	_edit_region(index, func(regions: Array, at: int) -> Variant:
		var bindings: Dictionary = ((regions[at] as Dictionary).get("bindings", {}) as Dictionary).duplicate()
		if alignment_id.is_empty():
			bindings.erase(role)
		else:
			bindings[role] = alignment_id
		(regions[at] as Dictionary)["bindings"] = bindings
		return regions)


func _commit_transition(index: int, field: NumberField) -> void:
	if not field.is_inside_tree() or not field.is_valid() or index >= _regions.size():
		return
	if field.value() == float((_regions[index] as Dictionary).get("transition_m", 0.0)):
		return
	field.set_meta(RegionParameters.STORED, field.text)
	_set_field(index, "transition_m", field.value())
