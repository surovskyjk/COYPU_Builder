class_name CrossingOptions
extends VBoxContainer
## A level crossing's part of the rule dialog (T-280, contract 5): where the roads cross the tracks, the protection and the deck.
##
## The places come from the backend (`crossing.candidates`): choosing one gives the dialog its tracks and its road, so nothing is typed.
## "Pick in the view" lets the user click one of the marked crossings instead. The protection and the deck are the rule's own until another
## is chosen; both rows hide for a rule that places a bare deck and barriers only (it names no `protection`).

## A place was chosen, here or in a view: a `crossing.candidates` entry.
signal candidate_chosen(candidate: Dictionary)
## The protection or the deck changed.
signal edited()
## "Pick in the view" was pressed.
signal pick_requested()

const CAPTION_WIDTH_PX := 150.0
const PROTECTIONS: Array[String] = ["crosses", "lights", "lights_half_barriers", "lights_full_barriers", "gates_pedestrian"]
const DECK_TYPES: Array[String] = ["rubber", "concrete", "timber", "asphalt"]
## The protections that only warn, by their crosses: a road user must see the train.
const NEEDS_SIGHT: Array[String] = ["crosses", "gates_pedestrian"]

var _candidates: Array = []
var _place := OptionButton.new()
var _pick := Button.new()
var _hint := Label.new()
var _protection := OptionButton.new()
var _deck := OptionButton.new()
var _protection_row: HBoxContainer
var _deck_row: HBoxContainer
var _whole := false


func _init() -> void:
	name = "CrossingOptions"
	_place.name = "Place"
	_trim(_place)
	_place.tooltip_text = tr("The places where a road of the project crosses a track. Choosing one names its tracks and its road.")
	_place.item_selected.connect(_on_place_selected)
	var row := _row(tr("Crossing"), _place)
	_pick.name = "PickPlace"
	_pick.text = tr("Pick in the view")
	_pick.tooltip_text = tr("Click one of the marked crossings of a road and a track, in 3D or in plan. Esc cancels.")
	_pick.pressed.connect(func() -> void: pick_requested.emit())
	row.add_child(_pick)
	_hint.name = "Hint"
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_hint.visible = false
	add_child(_hint)
	fill_options(_protection, PROTECTIONS, Callable(CrossingOptions, "protection_title"))
	_protection.name = "Protection"
	_protection.tooltip_text = tr("What warns the road users and closes the road before a train.")
	_protection.item_selected.connect(func(_index: int) -> void: edited.emit())
	_protection_row = _row(tr("Protection"), _protection)
	fill_options(_deck, DECK_TYPES, Callable(CrossingOptions, "deck_title"))
	_deck.name = "Deck"
	_deck.tooltip_text = tr("What the road lies on between and beside the rails.")
	_deck.item_selected.connect(func(_index: int) -> void: edited.emit())
	_deck_row = _row(tr("Deck"), _deck)
	set_candidates([])


static func protection_title(protection: String) -> String:
	match protection:
		"crosses":
			return TranslationServer.translate("Warning crosses only")
		"lights":
			return TranslationServer.translate("Lights")
		"lights_half_barriers":
			return TranslationServer.translate("Lights and half barriers")
		"lights_full_barriers":
			return TranslationServer.translate("Lights and full barriers")
		"gates_pedestrian":
			return TranslationServer.translate("Gates of a footpath")
	return protection


static func deck_title(deck_type: String) -> String:
	match deck_type:
		"rubber":
			return TranslationServer.translate("Rubber panels")
		"concrete":
			return TranslationServer.translate("Concrete panels")
		"timber":
			return TranslationServer.translate("Timber")
		"asphalt":
			return TranslationServer.translate("Asphalt with flange grooves")
	return deck_type


## One item per name in `names`, titled by `title_of`, the name in its metadata.
static func fill_options(option: OptionButton, names: Array[String], title_of: Callable) -> void:
	option.clear()
	for value: String in names:
		option.add_item(String(title_of.call(value)))
		option.set_item_metadata(option.item_count - 1, value)


## Selects the item of `value`; returns false when there is none.
static func select_value(option: OptionButton, value: String) -> bool:
	for index in option.item_count:
		if String(option.get_item_metadata(index)) == value:
			option.select(index)
			return true
	return false


## The title of a `crossing.candidates` entry: the road, the tracks, and where on the first track.
static func candidate_title(candidate: Dictionary) -> String:
	var names := PackedStringArray()
	var tracks: Array = candidate.get("tracks", [])
	for track: Dictionary in tracks:
		names.append(String(track.get("name", "")))
	if tracks.is_empty():
		return String(candidate.get("road_name", ""))
	var first: Dictionary = tracks[0]
	var title := TranslationServer.translate("%s × %s, %s, %s°") % [String(candidate.get("road_name", "")), ", ".join(names),
		Fmt.station(float(first.get("station", 0.0))), Fmt.number(float(first.get("angle_deg", 0.0)), 0)]
	if candidate.get("generator_id") != null:
		title += TranslationServer.translate(" (has a crossing)")
	return title


func set_candidates(candidates: Array) -> void:
	_candidates = candidates.duplicate(true)
	_place.clear()
	_place.add_item(tr("Choose a crossing…") if not _candidates.is_empty() else tr("No road crosses a track"))
	for candidate: Dictionary in _candidates:
		_place.add_item(candidate_title(candidate))
	_place.select(0)
	_place.disabled = _candidates.is_empty()
	_pick.disabled = _candidates.is_empty()


func candidates() -> Array:
	return _candidates


## Chooses the place `index` of [method candidates], as the option and a click in a view do.
func choose(index: int) -> void:
	if index < 0 or index >= _candidates.size():
		return
	_place.select(index + 1)
	_place.tooltip_text = _place.get_item_text(index + 1)
	candidate_chosen.emit(_candidates[index])


## Marks the place whose road is `road` and that holds one of `tracks`, without choosing it: what the dialog shows of a generator.
func show_place(road: String, tracks: Array) -> void:
	for index in _candidates.size():
		var candidate: Dictionary = _candidates[index]
		if String(candidate.get("road_id", "")) != road:
			continue
		for own: Dictionary in candidate.get("tracks", []):
			for track: Dictionary in tracks:
				var station := float(own.get("station", 0.0))
				if String(track.get("design", "")) == String(own.get("design_id", "")) and station >= float(track.get("s_from", 0.0)) \
						and station <= float(track.get("s_to", 0.0)):
					_place.select(index + 1)
					return


## Takes the rule's own protection and deck; a rule that names no protection hides both rows.
func set_rule(rule: Dictionary) -> void:
	var protection := String(rule.get("protection", ""))
	_whole = not protection.is_empty()
	_protection_row.visible = _whole
	_deck_row.visible = _whole
	if _whole:
		select_value(_protection, protection)
		select_value(_deck, String(rule.get("deck_type", "")))


## Shows a generator's own choice, where its inputs name one.
func set_inputs(inputs: Dictionary) -> void:
	if not String(inputs.get("protection", "")).is_empty():
		select_value(_protection, String(inputs["protection"]))
	if not String(inputs.get("deck_type", "")).is_empty():
		select_value(_deck, String(inputs["deck_type"]))


## The inputs of the choice, or nothing for a rule without a protection.
func inputs() -> Dictionary:
	if not _whole:
		return {}
	return {"protection": String(_protection.get_selected_metadata()), "deck_type": String(_deck.get_selected_metadata())}


func set_hint(text: String) -> void:
	_hint.text = text
	_hint.visible = not text.is_empty()


func place_option() -> OptionButton:
	return _place


func pick_button() -> Button:
	return _pick


func protection_option() -> OptionButton:
	return _protection


func deck_option() -> OptionButton:
	return _deck


func _on_place_selected(index: int) -> void:
	if index > 0:
		choose(index - 1)


func _trim(option: OptionButton) -> void:
	option.fit_to_longest_item = false
	option.clip_text = true
	option.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	option.custom_minimum_size = Vector2(200.0, 0.0)


func _row(caption: String, control: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	row.add_child(label)
	control.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(control)
	add_child(row)
	return row
