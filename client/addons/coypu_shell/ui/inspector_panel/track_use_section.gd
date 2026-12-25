class_name TrackUseSection
extends VBoxContainer
## The Inspector's Track category and Stations of a rail design (T-285): what the design checks read to choose a rule pack's limits.
## Both are read with `design.get` and set together with `design.set_track_use`, one history entry. Without a category the general
## limits apply; without station ranges no part of the design is held to the station limits.
##
## The ranges are typed as station pairs, separated by semicolons: `1.200-1.850; 2400-2600`, each station in any form of
## [method Fmt.parse_station], and shown in kilometres. An empty field means none. The field commits on Enter or when the focus leaves it; a text that is not such a list is refused beside it with the stored ranges put
## back. The backend holds the ranges to the design and joins those that meet, and the field shows what it stored.

## An edit of the ranges ended: the Inspector runs a rebuild that waited for it.
signal edit_finished()

const RAIL_MODES: Array[String] = ["heavy_rail", "light_rail_tram"]
const CATEGORIES: Array[String] = ["main", "regional", "siding", "tram"]

var _design_id := ""
var _category_value := ""
var _ranges_value: Array = []
var _category: OptionButton
var _stations: LineEdit
var _error: Label


func _init() -> void:
	name = "TrackUse"
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_theme_constant_override(&"separation", 2)
	visible = false
	add_child(_caption(tr("Track category")))
	_category = OptionButton.new()
	_category.name = "Category"
	_category.focus_mode = Control.FOCUS_ALL
	_category.fit_to_longest_item = false
	_category.clip_text = true
	_category.tooltip_text = tr("The checks take the rule pack's limits for this category. None: the general limits.")
	_category.add_item(tr("None", "track category"))
	for category: String in CATEGORIES:
		_category.add_item(category_title(category))
	_category.item_selected.connect(_on_category_selected)
	add_child(_category)
	add_child(_caption(tr("In a station (from–to in km)")))
	_stations = LineEdit.new()
	_stations.name = "Stations"
	_stations.placeholder_text = tr("None")
	_stations.tooltip_text = tr("The ranges of the design that lie in a station, such as 1.200-1.850; 2.400-2.600. The checks hold them to the rule pack's station limits.")
	_stations.text_submitted.connect(func(_text: String) -> void: _commit_stations())
	_stations.focus_exited.connect(_commit_stations)
	add_child(_stations)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)


static func category_title(category: String) -> String:
	match category:
		"main":
			return TranslationServer.translate("Main line")
		"regional":
			return TranslationServer.translate("Regional line")
		"siding":
			return TranslationServer.translate("Siding")
		"tram":
			return TranslationServer.translate("Tram track")
	return category


func category_picker() -> OptionButton:
	return _category


func stations_field() -> LineEdit:
	return _stations


func error_label() -> Label:
	return _error


## Shows the design `design_id` from its `design.get` reply; an empty reply, or a design that is no rail track, hides the section.
func show_design(design_id: String, design: Dictionary) -> void:
	_design_id = design_id
	visible = RAIL_MODES.has(String(design.get("mode", "")))
	_error.visible = false
	_take(design)


## The ranges as the field shows them, in kilometres: `1.200-1.850; 2.400-2.600`.
static func ranges_text(ranges: Array) -> String:
	var parts := PackedStringArray()
	for pair: Array in ranges:
		parts.append("%s-%s" % [_station_text(float(pair[0])), _station_text(float(pair[1]))])
	return "; ".join(parts)


## The ranges a text names, as `[[from, to], ...]`, or null when it is no such list. A hyphen or a dash parts the two stations.
## The field shows whole metres, so a station still as shown keeps its exact value of `stored`.
static func parse_ranges(text: String, stored: Array = []) -> Variant:
	var exact := {}
	for pair: Array in stored:
		for station: Variant in pair:
			exact[_station_text(float(station))] = float(station)
	var out: Array = []
	for part: String in text.replace("–", "-").split(";", false):
		if part.strip_edges().is_empty():
			continue
		var ends := part.split("-", false)
		if ends.size() != 2:
			return null
		var pair: Array = []
		for end: String in ends:
			var station: float = exact.get(end.strip_edges(), Fmt.parse_station(end))
			if not is_finite(station):
				return null
			pair.append(station)
		if float(pair[0]) >= float(pair[1]):
			return null
		out.append(pair)
	return out


## Kilometres without their unit; from 1000 km on, where a bare number would read as metres, with it.
static func _station_text(value: float) -> String:
	var shown := Fmt.station(value)
	return shown.trim_prefix("km ") if absf(value) < 999999.5 else shown


func _take(result: Dictionary) -> void:
	_category_value = String(result.get("category")) if result.get("category") is String else ""
	_ranges_value = result.get("station_ranges", []) if result.get("station_ranges") is Array else []
	_put_stored()


func _put_stored() -> void:
	_category.select(CATEGORIES.find(_category_value) + 1)
	_stations.text = ranges_text(_ranges_value)


func _on_category_selected(index: int) -> void:
	var chosen := "" if index <= 0 else CATEGORIES[index - 1]
	if chosen != _category_value:
		_send(chosen, _ranges_value)


func _commit_stations() -> void:
	edit_finished.emit()
	if not visible or _design_id.is_empty() or _stations.text == ranges_text(_ranges_value):
		return
	var ranges: Variant = parse_ranges(_stations.text, _ranges_value)
	if ranges == null:
		_put_stored()
		_show_error(tr("Type each range as two stations, the lower first, such as 1.200-1.850; 2.400-2.600."))
		return
	_send(_category_value, ranges)


## Coroutine. One command with both values. A refusal is shown and the stored values come back.
func _send(category: String, ranges: Array) -> void:
	var design_id := _design_id
	_error.visible = false
	var envelope := await Session.design_request("design.set_track_use", {
		"design_id": design_id, "category": null if category.is_empty() else category, "station_ranges": ranges,
	})
	if design_id != _design_id:
		return
	if envelope.type == "res":
		EventBus.status_message.emit(tr("Done. Ctrl+Z undoes it."))
		_take(envelope.result)
		return
	_put_stored()
	_show_error(Messages.of_error(envelope.error))


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _caption(text: String) -> Label:
	var label := Label.new()
	label.text = text
	label.theme_type_variation = &"MutedLabel"
	return label
