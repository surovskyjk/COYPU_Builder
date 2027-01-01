class_name SolidsInspectorSection
extends VBoxContainer
## The Inspector's **Volumes** (T-322, contract 5): the solids of a corridor between two stations, as `corridor.solids` gives them. Each
## has its title, its volume by the project's measuring rule and, muted under it, its material, its area at the picked place and its
## volume by the other rule. The range is at first that of the picked place's section region, or of the region chosen in the Inspector's
## list; each end can be typed, or taken **From the cursor**, the station the shared cursor last named on the track. **Copy as a table**
## puts the rows on the clipboard, a tab between the cells, as a spreadsheet pastes them.
##
## Every number is the backend's. A design without a corridor shows no section; one whose corridor is out of date says so.

## The user set an end, or chose a region: the editor keeps the range over a rebuild of the Inspector.
signal range_chosen(station_from: float, station_to: float)

## The solids are read once the document, the corridor and the selection have been quiet for so long, and only while the section is seen.
const QUIET_SEC := 0.3
const CAPTION_W := 42.0
const FIELD_W := 104.0

var _request := Callable()
var _copy_seam := Callable()
var _design := ""
var _whole := false  # a design's section, which hides while there is nothing to say
var _station := NAN  # the picked place's
var _from := StationField.new()
var _to := StationField.new()
var _ends := {}  # "from" | "to" -> its cursor Button
var _rows := VBoxContainer.new()
var _message := Label.new()
var _rule := Label.new()
var _copy := Button.new()
var _reply := {}
var _range := PackedFloat64Array([NAN, NAN])
var _cursor := NAN
var _generation := 0
var _unread := false  # a read waits until the section is seen again
var _holder: CanvasItem = null  # what the section stands in: it hides itself while it has nothing to say
var _reads := 0


func _init() -> void:
	name = "SolidsSection"
	visible = false
	add_theme_constant_override(&"separation", 4)
	_build()


func _ready() -> void:
	EventBus.station_hovered.connect(_on_station_hovered)
	EventBus.corridor_built.connect(_on_corridor_built)
	EventBus.corridor_region_selected.connect(_on_region_selected)
	Backend.document_changed.connect(_on_document_changed)
	_holder = get_parent() as CanvasItem
	if _holder != null:
		_holder.visibility_changed.connect(_on_holder_visibility_changed)


## `(method, params) -> IpcEnvelope`, a coroutine.
func set_request(request: Callable) -> void:
	_request = request


## Test seam: takes the text **Copy as a table** would put on the clipboard.
func set_copy_seam(seam: Callable) -> void:
	_copy_seam = seam


func design_id() -> String:
	return _design


func from_field() -> StationField:
	return _from


func to_field() -> StationField:
	return _to


## The **From the cursor** button of an end: "from" or "to".
func cursor_button(end: String) -> Button:
	return _ends[end]


func copy_button() -> Button:
	return _copy


func rows() -> VBoxContainer:
	return _rows


func message_text() -> String:
	return _message.text if _message.visible else ""


func rule_text() -> String:
	return _rule.text if _rule.visible else ""


## The newest `corridor.solids` answer.
func reply() -> Dictionary:
	return _reply


func reads() -> int:
	return _reads


## Coroutine. Shows the solids of the region a picked place `detail` of a corridor lies in, with their areas at the place; of `kept`,
## the range the user had chosen, when both its ends are given.
func show_place(detail: Dictionary, kept := Vector2(NAN, NAN)) -> void:
	_generation += 1
	var generation := _generation
	_design = String(detail.get("design_id", ""))
	_station = float(detail.get("station", NAN))
	_whole = false
	if kept.is_finite():
		_range = PackedFloat64Array([kept.x, kept.y])
		await read()
		return
	var record := await _send("design.get", {"design_id": _design})
	if generation != _generation or not is_instance_valid(self):
		return
	var regions: Array = record.result.get("section_regions", []) if record != null and record.type == "res" else []
	var index := int(detail.get("region_id", -1))
	_range = PackedFloat64Array([NAN, NAN])
	if index >= 0 and index < regions.size():
		_range = PackedFloat64Array([float((regions[index] as Dictionary).get("station_from", NAN)), float((regions[index] as Dictionary).get("station_to", NAN))])
	await read()


## Coroutine. Shows the solids of the whole corridor of `design`, or of the range `kept`.
func show_design(design: String, kept := Vector2(NAN, NAN)) -> void:
	_generation += 1
	_design = design
	_station = NAN
	_whole = true
	_range = PackedFloat64Array([kept.x, kept.y])
	await read()


## Coroutine. Reads the solids of the range again after a quiet moment: of the calls in one, the last alone reads. A section that is not
## seen reads when it is.
func read() -> void:
	if _design.is_empty():
		return
	_generation += 1
	var generation := _generation
	if is_inside_tree():
		await get_tree().create_timer(QUIET_SEC, true, false, true).timeout
	if generation != _generation or not is_instance_valid(self):
		return
	_unread = _holder != null and is_instance_valid(_holder) and not _holder.is_visible_in_tree()
	if _unread:
		return
	_reads += 1
	var params := {"design_id": _design}
	for end in 2:
		if is_finite(_range[end]):
			params[["station_from", "station_to"][end]] = _range[end]
	if is_finite(_station):
		params["station"] = _station
	var envelope := await _send("corridor.solids", params)
	if generation != _generation or not is_instance_valid(self):
		return
	if envelope == null or envelope.type != "res":
		visible = not _whole or is_finite(_range[0]) or is_finite(_range[1])  # a refused range stays, to be typed again
		_clear_rows()  # the volumes of another range must not stand under the refused one
		_rule.visible = false
		_say(Messages.of_error(envelope.error) if envelope != null else tr("No answer from the calculation service."), true)
		return
	_reply = envelope.result
	_show()


## Sets one end of the range, "from" or "to", and reads the solids again.
func set_range_end(end: String, station: float) -> void:
	_range[0 if end == "from" else 1] = station
	range_chosen.emit(_range[0], _range[1])
	read()


## Sets an end to the station the cursor last named on the track; false when it has named none.
func take_cursor(end: String) -> bool:
	if not is_finite(_cursor):
		return false
	set_range_end(end, _cursor)
	return true


func _on_holder_visibility_changed() -> void:
	if _unread and _holder.is_visible_in_tree():
		read()


## A solid's title: the section's own, else a plain name for a cut, a fill, the topsoil and the layers of the sections that ship, else
## the layer's code.
static func title_of(solid: Dictionary, zoned := false) -> String:
	var title := String(solid.get("title", ""))
	if not title.is_empty():
		return title
	match String(solid.get("kind", "")):
		"fill":
			if zoned:
				return TranslationServer.translate("Embankment (fill), all zones")
			return TranslationServer.translate("Embankment (fill)")
		"cut":
			return TranslationServer.translate("Excavation (cut)")
		"topsoil":
			return TranslationServer.translate("Topsoil strip")
	match String(solid.get("name", "")):
		"ballast":
			return TranslationServer.translate("Ballast bed")
		"ballast_2":
			return TranslationServer.translate("Ballast bed, second track")
		"sub_ballast":
			return TranslationServer.translate("Sub-ballast")
		"cable_trough":
			return TranslationServer.translate("Cable trough", "a layer of a cross-section")
		"platform":
			return TranslationServer.translate("Platform", "a layer of a cross-section")
		"slab":
			return TranslationServer.translate("Track slab", "a layer of a cross-section")
		"grass":
			return TranslationServer.translate("Grass", "a layer of a cross-section")
		"carriageway":
			return TranslationServer.translate("Carriageway", "a layer of a cross-section")
	return String(solid.get("name", ""))


## The table's text: a head, then a row per solid, with tabs between the cells and the other rule's volume at the end.
func table_text() -> String:
	var station := _station
	var head := PackedStringArray([tr("Solid"), tr("Material"), tr("Volume [m³]"), tr("Measured"), tr("Volume by the other rule [m³]")])
	if is_finite(station):
		head.append(tr("Area at %s [m²]") % Fmt.station(station))
	var lines := PackedStringArray(["%s – %s" % [Fmt.station(float(_reply.get("station_from", 0.0))), Fmt.station(float(_reply.get("station_to", 0.0)))],
		"\t".join(head)])
	for solid: Dictionary in _reply.get("solids", []):
		var measure: Dictionary = solid.get("measure", {})
		var other: Array = solid.get("other", [])
		var cells := PackedStringArray([title_of(solid, _zoned()), String(solid.get("material", "")), _number(measure.get("volume_m3")),
			MeasureRules.basis_text(String(measure.get("basis", ""))), _number((other[0] as Dictionary).get("volume_m3")) if not other.is_empty() else ""])
		if is_finite(station):
			cells.append(_number(measure.get("area_m2")))
		lines.append("\t".join(cells))
	return "\n".join(lines)


func copy_table() -> void:
	if _copy_seam.is_valid():
		_copy_seam.call(table_text())
	else:
		DisplayServer.clipboard_set(table_text().replace(Fmt.MINUS, "-"))
	EventBus.status_message.emit(tr("The volumes were copied as a table."))


static func _number(value: Variant) -> String:
	return Fmt.number(float(value), 2) if value != null else ""


func _send(method: String, params: Dictionary) -> IpcEnvelope:
	var request := _request if _request.is_valid() else Callable(Backend, "request")
	return await request.call(method, params)


func _show() -> void:
	_clear_rows()
	var reason := String(_reply.get("reason", ""))
	var solids: Array = _reply.get("solids", [])
	if not reason.is_empty():
		_rule.visible = false
		visible = not _whole or reason != "corridor_not_built"
		_say(_reason_text(reason))
		return
	visible = true
	_say("")
	_range = PackedFloat64Array([float(_reply.get("station_from", 0.0)), float(_reply.get("station_to", 0.0))])
	_from.set_value(_range[0])
	_to.set_value(_range[1])
	for solid: Dictionary in solids:
		_add_solid(solid, _zoned())
	_copy.disabled = solids.is_empty()
	var bases := PackedStringArray()
	for solid: Dictionary in solids:
		var said := MeasureRules.sentence(String((solid.get("measure", {}) as Dictionary).get("basis", "")))
		if not said.is_empty() and not bases.has(said):
			bases.append(said)
	_rule.text = " ".join(bases)
	_rule.visible = not bases.is_empty()


## Whether the fill is listed with its zones under it.
func _zoned() -> bool:
	return _reply.get("solids", []).any(func(solid: Dictionary) -> bool: return String(solid.get("kind", "")) == "fill_zone")


func _add_solid(solid: Dictionary, zoned: bool) -> void:
	var measure: Dictionary = solid.get("measure", {})
	var box := MarginContainer.new()
	box.name = "Solid_" + String(solid.get("code", "")).replace(".", "_")
	box.add_theme_constant_override(&"margin_left", 12 if String(solid.get("kind", "")) == "fill_zone" else 0)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 0)
	box.add_child(column)
	var row := HBoxContainer.new()
	row.name = "Row"
	column.add_child(row)
	var title := Label.new()
	title.name = "Title"
	DataText.show(title, title_of(solid, zoned))
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	title.mouse_filter = Control.MOUSE_FILTER_PASS
	title.tooltip_text = String(solid.get("code", ""))
	row.add_child(title)
	var volume := Label.new()
	volume.name = "Volume"
	volume.text = tr("%s m³") % _number(measure.get("volume_m3"))
	volume.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	volume.size_flags_vertical = Control.SIZE_SHRINK_BEGIN
	row.add_child(volume)
	var parts := PackedStringArray()
	if not String(solid.get("material", "")).is_empty():
		parts.append(String(solid.get("material", "")))
	if measure.get("area_m2") != null:
		parts.append((tr("%s m² at %s", "an area and its station") % [_number(measure.get("area_m2")), Fmt.station(_station)]).replace(" m²", "\u00a0m²"))
	for other: Dictionary in solid.get("other", []):
		parts.append(MeasureRules.volume_text(float(other.get("volume_m3", 0.0)), String(other.get("basis", ""))))
	if not String(solid.get("sleepers", "")).is_empty():
		parts.append(MeasureRules.sleeper_text(String(solid.get("sleepers", ""))))
	if not parts.is_empty():
		var detail := Label.new()
		detail.name = "Detail"
		DataText.show(detail, " · ".join(parts))
		detail.theme_type_variation = &"MutedLabel"
		detail.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		column.add_child(detail)
	_rows.add_child(box)


func _clear_rows() -> void:
	for child: Node in _rows.get_children():
		_rows.remove_child(child)
		child.free()
	_copy.disabled = true


func _say(text: String, problem := false) -> void:
	_message.text = text
	_message.theme_type_variation = &"ErrorLabel" if problem else &"MutedLabel"
	_message.visible = not text.is_empty()


static func _reason_text(reason: String) -> String:
	match reason:
		"no_terrain":
			return TranslationServer.translate("A terrain of the project is not available, so the corridor has no volumes.")
		"corridor_not_built":
			return TranslationServer.translate("Build the corridor to see its volumes.")
	return TranslationServer.translate("The corridor is out of date: build it again to see its volumes.")


func _on_station_hovered(alignment_id: String, station: float, _source: StringName) -> void:
	if alignment_id == _design and is_finite(station):
		set_cursor(station)


## The station **From the cursor** takes.
func set_cursor(station: float) -> void:
	_cursor = station
	for end: String in _ends:
		(_ends[end] as Button).disabled = false


func _on_corridor_built(design: String) -> void:
	if design == _design:
		read()


func _on_document_changed(_change: Dictionary) -> void:
	read()


func _on_region_selected(design: String, station_from: float, station_to: float) -> void:
	if design != _design:
		return
	_range = PackedFloat64Array([station_from, station_to])
	range_chosen.emit(station_from, station_to)
	read()


func _build() -> void:
	var title := Label.new()
	title.name = "Title"
	title.theme_type_variation = &"PanelTitle"
	title.text = tr("Volumes")
	add_child(title)
	for end: String in ["from", "to"]:
		var first := end == "from"
		var row := HBoxContainer.new()
		row.name = "Range_" + end
		add_child(row)
		var caption := Label.new()
		caption.name = "Caption"
		caption.text = tr("From", "a station range") if first else tr("To", "a station range")
		caption.custom_minimum_size.x = CAPTION_W
		caption.theme_type_variation = &"MutedLabel"
		row.add_child(caption)
		var field := _from if first else _to
		field.name = "Station"
		field.custom_minimum_size.x = FIELD_W
		field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		field.tooltip_text = tr("The volumes start at this station") if first else tr("The volumes end at this station")
		field.value_edited.connect(func(value: float) -> void: set_range_end(end, value))
		row.add_child(field)
		var button := Button.new()
		button.name = "Cursor"
		button.text = tr("From the cursor")
		button.tooltip_text = tr("Take the station the cursor last pointed at on this track, in the view or the profile")
		button.disabled = true
		button.pressed.connect(func() -> void: take_cursor(end))
		row.add_child(button)
		_ends[end] = button
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.visible = false
	add_child(_message)
	_rows.name = "Solids"
	_rows.add_theme_constant_override(&"separation", 4)
	add_child(_rows)
	_rule.name = "Rule"
	_rule.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_rule.theme_type_variation = &"MutedLabel"
	_rule.visible = false
	add_child(_rule)
	_copy.name = "Copy"
	_copy.text = tr("Copy as a table")
	_copy.tooltip_text = tr("Copy the volumes to the clipboard, ready to paste into a spreadsheet")
	_copy.disabled = true
	_copy.pressed.connect(copy_table)
	add_child(_copy)
