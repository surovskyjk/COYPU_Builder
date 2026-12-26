class_name AddRegionOffer
extends ConfirmationDialog
## What Build corridor asks when the design has no section (T-299): it says so and offers one region over the whole design, with the
## section the user picks from those of the design's mode. [signal added] says the region is there, and the build then runs.

signal added(design_id: String)

const WIDTH_PX := 460

var _request := Callable()
var _design_id := ""
var _sentence: Label
var _sections: OptionButton
var _error: Label


func _init() -> void:
	name = "AddRegionOffer"
	title = tr("Build corridor")
	ok_button_text = tr("Add a section region")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	min_size = Vector2i(WIDTH_PX, 0)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 8)
	add_child(column)
	_sentence = _wrapped()
	column.add_child(_sentence)
	_sections = OptionButton.new()
	_sections.name = "Sections"
	_sections.fit_to_longest_item = false
	_sections.clip_text = true
	column.add_child(_sections)
	_error = _wrapped()
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	column.add_child(_error)
	confirmed.connect(accept)


## `request` is `(method, params) -> IpcEnvelope` (a coroutine).
func setup(request: Callable) -> void:
	_request = request


## Coroutine. Shows the offer for `design_id` with `sentence`, the backend's refusal, and lists the sections of the design's mode.
func offer(design_id: String, sentence: String) -> void:
	_design_id = design_id
	_sentence.text = sentence
	_error.visible = false
	_sections.clear()
	var mode := ""
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == design_id:
			mode = String(entry.get("mode", ""))
	var listed: IpcEnvelope = await _request.call("section.list", {})
	if design_id != _design_id:
		return
	if listed != null and listed.type == "res":
		for row: Dictionary in listed.result.get("sections", []):
			if row.get("section_ref") != null and (mode.is_empty() or String(row.get("mode", "")) == mode):
				DataText.add_item(_sections, String(row.get("name", "")))
				_sections.set_item_metadata(_sections.item_count - 1, String(row["section_ref"]))
	get_ok_button().disabled = _sections.item_count == 0
	if _sections.item_count == 0:
		_show_error(tr("The project has no section for this kind of line. Import a pack that has one."))
	popup_centered(Vector2i(WIDTH_PX, 0))


## Coroutine. Adds one region of the chosen section over the whole design (`section.assign`).
func accept() -> void:
	if _sections.selected < 0 or get_ok_button().disabled:
		return
	# the stations are read as they came: a Vector2 would round the end to float32, which can lie past the design's end
	var regions: Array = []
	for entry: Dictionary in Session.alignments():
		if String(entry.get("alignment_id", "")) == _design_id:
			regions = SectionRegionsPanel.added([], String(_sections.get_selected_metadata()), float(entry.get("station_start", 0.0)),
				float(entry.get("station_end", 0.0)))
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await _request.call("section.assign", {"design_id": _design_id, "regions": regions})
	get_ok_button().disabled = false
	if envelope == null or envelope.type != "res":
		_show_error(Messages.of_error(envelope.error) if envelope != null else tr("The section could not be added."))
		return
	hide()
	added.emit(_design_id)


func section_choice() -> OptionButton:
	return _sections


func sentence_text() -> String:
	return _sentence.text


func error_text() -> String:
	return _error.text if _error.visible else ""


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = true


func _wrapped() -> Label:
	var label := Label.new()
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size.x = WIDTH_PX - 32
	return label
