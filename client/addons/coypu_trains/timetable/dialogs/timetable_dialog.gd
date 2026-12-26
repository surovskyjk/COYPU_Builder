class_name TimetableDialog
extends ConfirmationDialog
## What the timetable's dialogs share (T-311): rows of a caption and a field, a line that tells what will be done, and one for a refusal. A
## dialog stays open while its fields are wrong or the backend refuses.

const WIDTH_PX := 460
const FIELD_PX := 230.0

var store: TimetableStore
var _grid := GridContainer.new()
var _body := VBoxContainer.new()
var _told := Label.new()
var _error := Label.new()
var _busy := false


func _init() -> void:
	exclusive = false
	visible = false
	dialog_hide_on_ok = false
	cancel_button_text = tr("Cancel")
	min_size = Vector2i(WIDTH_PX, 0)
	_body.add_theme_constant_override(&"separation", 8)
	add_child(_body)
	_grid.columns = 2
	_grid.add_theme_constant_override(&"h_separation", 10)
	_grid.add_theme_constant_override(&"v_separation", 6)
	_body.add_child(_grid)
	for label: Label in [_told, _error]:
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		label.custom_minimum_size.x = WIDTH_PX - 40.0
		label.visible = false
		_body.add_child(label)
	_told.theme_type_variation = &"MutedLabel"
	_error.theme_type_variation = &"ErrorLabel"
	confirmed.connect(func() -> void: submit())


## Coroutine. OK: runs [method _submit] once at a time and closes the dialog when it returns true.
func submit() -> bool:
	if _busy:
		return false
	refuse("")
	_busy = true
	var done: bool = await _submit()
	_busy = false
	if done:
		hide()
	return done


## Coroutine. Does the dialog's work; false leaves it open.
func _submit() -> bool:
	return true


func popup_here() -> void:
	refuse("")
	reset_size()
	if is_inside_tree():
		popup_centered(Vector2i(WIDTH_PX, 0))


func tell(text: String) -> void:
	_told.text = text
	_told.visible = not text.is_empty()


func told() -> String:
	return _told.text


func refuse(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()


func error_text() -> String:
	return _error.text


func add_field(caption: String, field: Control, tip := "") -> void:
	var label := Label.new()
	label.text = caption
	_grid.add_child(label)
	field.custom_minimum_size.x = maxf(field.custom_minimum_size.x, FIELD_PX)
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	field.tooltip_text = tip
	_grid.add_child(field)
	if field is LineEdit:
		register_text_enter(field)


## A choice that does not grow with its longest item, and tells the whole of the chosen one in its tooltip.
static func option() -> OptionButton:
	var button := OptionButton.new()
	button.fit_to_longest_item = false
	button.clip_text = true
	button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	button.item_selected.connect(func(index: int) -> void: button.tooltip_text = button.get_item_text(index))
	return button


## The project's runs in `button`, after an item for none.
static func fill_runs(button: OptionButton, chosen := "") -> void:
	button.clear()
	button.add_item(TranslationServer.translate("None"))
	button.set_item_metadata(0, "")
	for summary: Dictionary in Session.runs():
		button.add_item(PlanText.run_label(summary))
		button.set_item_metadata(button.item_count - 1, String(summary["run_id"]))
		if String(summary["run_id"]) == chosen:
			button.select(button.item_count - 1)


static func fill_vehicles(button: OptionButton) -> void:
	button.clear()
	button.add_item(TranslationServer.translate("Any"))
	button.set_item_metadata(0, "")
	for id: String in VehicleNames.ids():
		button.add_item(VehicleNames.name_of(id))
		button.set_item_metadata(button.item_count - 1, id)


static func chosen(button: OptionButton) -> String:
	return String(button.get_selected_metadata()) if button.selected >= 0 else ""


## The time typed in `field`; a wrong one is told, and gives NAN.
func clock_in(field: LineEdit, what: String) -> float:
	var at := ClockText.parse(field.text)
	if is_nan(at):
		refuse(tr("%s: write a time such as 6:30.") % what)
	return at
