class_name JunctionInspectorSection
extends VBoxContainer
## The Inspector's section of a placed junction (T-188, contract item 5): its family and kind, its station (editable), Flip hand, Flip
## direction, its status with the reason when it is flagged, its legs as links that select each leg's design, and Delete. Every change
## sends exactly one command, so each is one undo step: the station and the flips send `junction.set` with the one value changed,
## Delete sends `junction.delete`. The values shown are the backend's: the view follows each reply through `document.changed`. A refusal
## shows its sentence under the section.
##
## The owner binds [method bind] to a Callable `(method, params) -> IpcEnvelope`.

## A command the section sent was answered.
signal committed(method: String, envelope: IpcEnvelope)

const REFUSAL_COLOUR := Color(1.0, 0.45, 0.42)
const FLAG_COLOUR := Color(1.0, 0.62, 0.12)
const CAPTION_WIDTH_PX := 110.0
## Metres to the millimetre in the station field; the chainage in km to the metre's thousandth, which is the millimetre (T-199 item 12).
const STATION_METRE_DECIMALS := 3
const CHAINAGE_KM_DECIMALS := 6

var _send := Callable()
var _junction: Dictionary = {}
var _leg_names := {}
var _heading := Label.new()
var _status := Label.new()
var _rows := VBoxContainer.new()
var _message := Label.new()
var _station: NumberField
var _flip_hand: Button
var _flip_direction: Button
var _delete: Button
var _leg_links := {}  # design id -> LinkButton
var _sent := 0


func _init() -> void:
	name = "JunctionSection"
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	_heading.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_heading)
	_status.name = "Status"
	_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_status)
	_rows.name = "Rows"
	add_child(_rows)
	_message.name = "Message"
	_message.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_message.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	add_child(_message)


func bind(send: Callable) -> void:
	_send = send


## Shows `junction` (a `junction.list` entry). `leg_names` maps a leg's design id to the name the Layers panel shows.
func show_junction(junction: Dictionary, leg_names: Dictionary = {}) -> void:
	_junction = junction.duplicate(true)
	_leg_names = leg_names.duplicate()
	_build()


func junction_id() -> String:
	return String(_junction.get("id", ""))


func station_field() -> NumberField:
	return _station


func flip_hand_button() -> Button:
	return _flip_hand


func flip_direction_button() -> Button:
	return _flip_direction


func delete_button() -> Button:
	return _delete


func leg_link(design_id: String) -> LinkButton:
	return _leg_links.get(design_id)


func status_text() -> String:
	return _status.text


func message_text() -> String:
	return _message.text


func heading_text() -> String:
	return _heading.text


## How many commands the section sent.
func commands_sent() -> int:
	return _sent


## Coroutine. Moves the junction to `station` (absolute metres): one `junction.set`.
func set_station(station: float) -> IpcEnvelope:
	return await _commit("junction.set", {"id": junction_id(), "station": station})


## Coroutine. The leg leaves to the other side: one `junction.set` with the other hand.
func flip_hand() -> IpcEnvelope:
	var placement: Dictionary = _junction.get("placement", {})
	var hand := "right" if String(placement.get("hand", "left")) == "left" else "left"
	return await _commit("junction.set", {"id": junction_id(), "hand": hand})


## Coroutine. The junction faces the other way: one `junction.set` with the other direction.
func flip_direction() -> IpcEnvelope:
	var placement: Dictionary = _junction.get("placement", {})
	return await _commit("junction.set", {"id": junction_id(), "direction": -int(placement.get("direction", 1))})


## Coroutine. Deletes the junction and its legs: one `junction.delete`.
func delete_junction() -> IpcEnvelope:
	return await _commit("junction.delete", {"id": junction_id()})


## The sentence of a junction's status: "Sound", or "Flagged:" and the reason's translated sentence.
static func status_sentence(junction: Dictionary) -> String:
	if String(junction.get("status", "")) != "flagged":
		return TranslationServer.translate("Sound")
	var reason: Variant = junction.get("reason")
	var why := JunctionMessages.text_of(reason) if reason is Dictionary else ""
	return TranslationServer.translate("Flagged: %s") % why if not why.is_empty() else TranslationServer.translate("Flagged")


## The name of a hand, as the Inspector and the readout show it.
static func hand_text(hand: String) -> String:
	return TranslationServer.translate("Left") if hand == "left" else TranslationServer.translate("Right")


## The name of a direction, as the Inspector and the readout show it.
static func direction_text(direction: int) -> String:
	return TranslationServer.translate("Increasing stations") if direction > 0 else TranslationServer.translate("Decreasing stations")


func _commit(method: String, params: Dictionary) -> IpcEnvelope:
	if junction_id().is_empty() or not _send.is_valid():
		return null
	_sent += 1
	var envelope: IpcEnvelope = await _send.call(method, params)
	if envelope != null and envelope.type != "res":
		_message.text = JunctionMessages.text_of(envelope.error)
	elif envelope != null:
		_message.text = ""
	committed.emit(method, envelope)
	return envelope


func _build() -> void:
	for child in _rows.get_children():
		_rows.remove_child(child)
		child.queue_free()
	_leg_links.clear()
	_message.text = ""
	var placement: Dictionary = _junction.get("placement", {})
	_heading.text = tr("%s · %s") % [String(_junction.get("family_name", "")), JunctionMessages.kind_title(String(_junction.get("kind", "")))]
	var flagged := String(_junction.get("status", "")) == "flagged"
	_status.text = status_sentence(_junction)
	if flagged:
		_status.add_theme_color_override(&"font_color", FLAG_COLOUR)
	else:
		_status.remove_theme_color_override(&"font_color")
	_station = NumberField.new()
	_station.name = "Station"
	_station.display_decimals = STATION_METRE_DECIMALS
	_station.set_value(float(placement.get("station", 0.0)))
	_station.tooltip_text = tr("The station of the junction on its main track, in metres. Enter moves it.")
	_station.text_submitted.connect(func(_text: String) -> void:
		if _station.is_valid():
			set_station(_station.value()))
	_row(tr("Station [m]"), _station)
	var station_label := Label.new()
	station_label.name = "StationKm"
	station_label.text = Fmt.station(float(placement.get("station", 0.0)), CHAINAGE_KM_DECIMALS)
	_row(tr("Chainage"), station_label)
	var hand_label := Label.new()
	hand_label.name = "Hand"
	hand_label.text = hand_text(String(placement.get("hand", "left")))
	_row(tr("Hand"), hand_label)
	var direction_label := Label.new()
	direction_label.name = "Direction"
	direction_label.text = direction_text(int(placement.get("direction", 1)))
	direction_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_row(tr("Direction"), direction_label)
	var buttons := HBoxContainer.new()
	buttons.name = "Buttons"
	_flip_hand = Button.new()
	_flip_hand.name = "FlipHand"
	_flip_hand.text = tr("Flip hand")
	_flip_hand.tooltip_text = tr("The leg leaves to the other side.")
	_flip_hand.pressed.connect(func() -> void: flip_hand())
	buttons.add_child(_flip_hand)
	_flip_direction = Button.new()
	_flip_direction.name = "FlipDirection"
	_flip_direction.text = tr("Flip direction")
	_flip_direction.tooltip_text = tr("The junction faces the other way along its main track.")
	_flip_direction.pressed.connect(func() -> void: flip_direction())
	buttons.add_child(_flip_direction)
	_rows.add_child(buttons)
	var legs: Dictionary = _junction.get("legs", {})
	if not legs.is_empty():
		var caption := Label.new()
		caption.text = tr("Legs")
		caption.theme_type_variation = &"PanelTitle"
		_rows.add_child(caption)
		var keys: Array = legs.keys()
		keys.sort()
		for key: String in keys:
			var design := String(legs[key])
			var link := LinkButton.new()
			link.name = "Leg_%s" % key
			link.text = String(_leg_names.get(design, key))
			link.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
			link.tooltip_text = "\n".join(PackedStringArray([link.text, tr("Selects the leg's design.")]))
			link.pressed.connect(func() -> void: Session.selection().select(SelectionState.KIND_ALIGNMENT, design))
			_rows.add_child(link)
			_leg_links[design] = link
	_delete = Button.new()
	_delete.name = "Delete"
	_delete.text = tr("Delete junction")
	_delete.tooltip_text = tr("Deletes the junction and its legs. Ctrl+Z brings them back.")
	_delete.pressed.connect(func() -> void: delete_junction())
	_rows.add_child(_delete)
	visible = true


func _row(caption: String, field: Control) -> void:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	row.add_child(label)
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	_rows.add_child(row)
