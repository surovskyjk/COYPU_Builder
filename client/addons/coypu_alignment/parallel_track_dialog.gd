class_name ParallelTrackDialog
extends ConfirmationDialog
## "Add parallel track…" of the Construct tab (T-178, ADR 0015 §8): the side of the new track and its spacing. The spacing starts at the
## project template's, which the backend gives (`design.parallel_default`); the client never reads the template. Left as it is, the
## request names no rule, and the backend takes the template's spacing with its widening table. A changed spacing is sent with the
## template's widening rows. Without a template the field starts empty and says why. A refusal shows the backend's sentence and keeps
## the dialog open. Two optional stations (T-244) cut the track to a range of the reference: each takes the shared cursor's station
## with its button, and empty fields mean the whole length.

## The backend added the track `design_id`, derived from `reference_id`.
signal added(design_id: String, reference_id: String)

const SIDE_LEFT := 1
const SIDE_RIGHT := -1
const MISSING_TEMPLATE := "design.parallel.no_template"
const MISSING_SPACING := "design.parallel.no_track_spacing"

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _reference_id := ""
var _default_rule: Dictionary = {}
var _side: OptionButton
var _spacing: NumberField
var _from: NumberField
var _to: NumberField
var _from_cursor: Button
var _to_cursor: Button
var _hint: Label
var _error: Label
var _busy := false
var _cursor := NAN


func _init() -> void:
	min_size = Vector2i(420, 0)
	exclusive = true
	dialog_hide_on_ok = false
	title = tr("Add a parallel track")
	ok_button_text = tr("Add")
	cancel_button_text = tr("Cancel")
	_build()
	confirmed.connect(_on_confirmed)


func _ready() -> void:
	if not EventBus.station_hovered.is_connected(_on_station_hovered):
		EventBus.station_hovered.connect(_on_station_hovered)


func _exit_tree() -> void:
	if EventBus.station_hovered.is_connected(_on_station_hovered):
		EventBus.station_hovered.disconnect(_on_station_hovered)


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## The params of `design.add_parallel` for the track derived from `reference_id` on `side` at `spacing` metres. `default_rule` is the
## backend's default (empty when there is none): an unchanged spacing sends no rule, so the backend applies the template; a changed
## one keeps the default's widening rows. Returns `{"error": sentence}` for a spacing that is not a positive number.
## `station_from` and `station_to` are the extent's stations (T-244), null when empty: `extent_params` decides.
static func add_params(
	reference_id: String,
	side: int,
	spacing: Variant,
	default_rule: Dictionary,
	station_from: Variant = null,
	station_to: Variant = null,
) -> Dictionary:
	if spacing == null or not (float(spacing) > 0.0):
		return {"error": TranslationServer.translate("Enter the spacing of the new track, in metres.")}
	var params := {"reference_id": reference_id, "side": side}
	if default_rule.is_empty() or float(default_rule.get("d", 0.0)) != float(spacing):
		var rule := {"d": float(spacing)}
		if not default_rule.is_empty():
			rule["widening"] = (default_rule.get("widening", []) as Array).duplicate(true)
		params["rule"] = rule
	var extent := extent_params(station_from, station_to)
	if extent.has("error"):
		return extent
	params.merge(extent)
	return {"params": params}


## The `extent` of `design.add_parallel` (T-244): none when both stations are empty, the two stations when both are numbers, and an
## error sentence when only one is filled or a filled one is not a number.
static func extent_params(station_from: Variant, station_to: Variant) -> Dictionary:
	if station_from == null and station_to == null:
		return {}
	if station_from == null or station_to == null:
		return {"error": TranslationServer.translate("Fill both stations of the extent, or leave both empty for the whole length.")}
	if not (is_finite(float(station_from)) and is_finite(float(station_to))):
		return {"error": TranslationServer.translate("Enter the stations of the extent as numbers, in metres.")}
	return {"extent": {"station_from": float(station_from), "station_to": float(station_to)}}


## The hint under the spacing: where the default comes from, or why there is none. `reply` is a `design.parallel_default` result; its
## `missing` is read by its key.
static func hint_of(reply: Dictionary) -> String:
	var rule: Variant = reply.get("rule")
	if rule is Dictionary:
		var rows := (rule.get("widening", []) as Array).size()
		var text := TranslationServer.translate("The default is the template “%s”.") % String(reply.get("template", ""))
		if rows > 0:
			text += " " + TranslationServer.translate_plural("Its %s widening row is kept.", "Its %s widening rows are kept.", rows) % Fmt.count(rows)
		return text
	var missing: Variant = reply.get("missing")
	var key := String(missing.get("key", "")) if missing is Dictionary else ""
	match key:
		MISSING_SPACING:
			var args: Dictionary = missing.get("args", {})
			return TranslationServer.translate("The template “%s” gives no spacing: enter one.") % String(args.get("template", ""))
		_:
			return TranslationServer.translate("The project has no template to take a spacing from: enter one.")


# --- the dialog --------------------------------------------------------------------------------------------

## Coroutine. Opens the dialog for a track derived from `reference_id`, with the spacing the backend gives as the default.
func open_for(reference_id: String) -> void:
	_reference_id = reference_id
	_default_rule = {}
	_spacing.text = ""
	_from.text = ""
	_to.text = ""
	_side.select(0)
	_show_error("")
	_hint.text = ""
	popup_centered(Vector2i(420, 0))
	var envelope: IpcEnvelope = await requester.call("design.parallel_default", {})
	if envelope == null or envelope.type != "res":
		_hint.text = hint_of({})
		return
	set_default(envelope.result)


## Takes a `design.parallel_default` result: its rule's spacing fills the field, and the hint says where it comes from.
func set_default(reply: Dictionary) -> void:
	var rule: Variant = reply.get("rule")
	_default_rule = rule if rule is Dictionary else {}
	if not _default_rule.is_empty():
		_spacing.set_value(float(_default_rule.get("d", 0.0)))
	_hint.text = hint_of(reply)


func reference_id() -> String:
	return _reference_id


func spacing_field() -> NumberField:
	return _spacing


func from_field() -> NumberField:
	return _from


func to_field() -> NumberField:
	return _to


func from_cursor_button() -> Button:
	return _from_cursor


func to_cursor_button() -> Button:
	return _to_cursor


func side_choice() -> OptionButton:
	return _side


func hint_text() -> String:
	return _hint.text


func error_text() -> String:
	return _error.text


## The side the choice holds: +1 left, -1 right.
func side() -> int:
	return SIDE_RIGHT if _side.selected == 1 else SIDE_LEFT


## Coroutine. Sends `design.add_parallel`. True when the backend added the track; a refusal shows its sentence and keeps the dialog.
func submit() -> bool:
	if _busy:
		return false
	var spacing: Variant = _spacing.value() if _spacing.is_valid() and not _spacing.text.strip_edges().is_empty() else null
	var built := add_params(_reference_id, side(), spacing, _default_rule, _station_of(_from), _station_of(_to))
	if built.has("error"):
		_show_error(String(built["error"]))
		return false
	_busy = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await requester.call("design.add_parallel", built["params"])
	_busy = false
	get_ok_button().disabled = false
	if envelope == null or envelope.type != "res":
		var message := tr("The backend did not answer.")
		if envelope != null and not Messages.of_error(envelope.error).is_empty():
			message = Messages.of_error(envelope.error)
		_show_error(message)
		return false
	_show_error("")
	hide()
	added.emit(String(envelope.result.get("design_id", "")), _reference_id)
	return true


## A station field as the extent takes it: null when empty, NaN when its text is not a number.
static func _station_of(field: NumberField) -> Variant:
	if field.text.strip_edges().is_empty():
		return null
	return field.value() if field.is_valid() else NAN


func _on_station_hovered(alignment_id: String, station: float, _source: StringName) -> void:
	if alignment_id != _reference_id:
		return
	_cursor = station
	_refresh_cursor_buttons()


func _refresh_cursor_buttons() -> void:
	var known := is_finite(_cursor)
	for button: Button in [_from_cursor, _to_cursor]:
		button.disabled = not known
		button.tooltip_text = Fmt.length_m(_cursor, 3) if known else tr("Hover the reference to take its station.")


func _take_cursor(field: NumberField) -> void:
	if is_finite(_cursor):
		field.set_value(_cursor)


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func _on_confirmed() -> void:
	submit()


func _build() -> void:
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	var side_row := HBoxContainer.new()
	side_row.name = "SideRow"
	var side_label := Label.new()
	side_label.text = tr("Side")
	side_label.custom_minimum_size.x = 120.0
	side_row.add_child(side_label)
	_side = OptionButton.new()
	_side.name = "Side"
	_side.add_item(tr("Left of the direction of travel"))
	_side.add_item(tr("Right of the direction of travel"))
	_side.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	side_row.add_child(_side)
	box.add_child(side_row)
	var spacing_row := HBoxContainer.new()
	spacing_row.name = "SpacingRow"
	var spacing_label := Label.new()
	spacing_label.text = tr("Spacing (m)")
	spacing_label.custom_minimum_size.x = 120.0
	spacing_row.add_child(spacing_label)
	_spacing = NumberField.new()
	_spacing.name = "Spacing"
	_spacing.minimum = 0.0
	_spacing.minimum_exclusive = true
	_spacing.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	spacing_row.add_child(_spacing)
	box.add_child(spacing_row)
	box.add_child(_station_row(tr("From station"), "FromStation", "FromCursor", true))
	box.add_child(_station_row(tr("To station"), "ToStation", "ToCursor", false))
	var extent_hint := Label.new()
	extent_hint.name = "ExtentHint"
	extent_hint.text = tr("Leave both empty for the whole length of the reference.")
	extent_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	extent_hint.custom_minimum_size.x = 420 - 48
	box.add_child(extent_hint)
	_hint = Label.new()
	_hint.name = "Hint"
	_hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapped label with no width asks for one word per line, which would make the dialog as tall as the screen.
	_hint.custom_minimum_size.x = 420 - 48
	box.add_child(_hint)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size.x = 420 - 48
	_error.add_theme_color_override(&"font_color", Color(1.0, 0.55, 0.45))
	_error.visible = false
	box.add_child(_error)
	_refresh_cursor_buttons()


## One station of the extent: its label, its field and the button that takes the shared cursor's station.
func _station_row(label_text: String, row_name: String, button_name: String, is_from: bool) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.name = row_name + "Row"
	var label := Label.new()
	label.text = label_text
	label.custom_minimum_size.x = 120.0
	row.add_child(label)
	var field := NumberField.new()
	field.name = row_name
	field.display_decimals = 3
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	var button := Button.new()
	button.name = button_name
	button.text = tr("Use cursor")
	button.pressed.connect(_take_cursor.bind(field))
	row.add_child(button)
	if is_from:
		_from = field
		_from_cursor = button
	else:
		_to = field
		_to_cursor = button
	return row
