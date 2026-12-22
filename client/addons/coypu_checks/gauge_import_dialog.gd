class_name GaugeImportDialog
extends ConfirmationDialog
## "Import gauge…" of the Checks group (T-264, contract 3): a gauge outline read from a DXF (a closed LWPOLYLINE or POLYLINE, on the
## layer the user names, or the drawing's only closed polyline) or a CSV of offset and height pairs, in metres from the track centre and
## the top of rail, written into the active rule pack of the selected mode under a name. "Make it the pack's default gauge" makes the
## clearance check use it. A built-in pack is first copied into the project; the copy takes the pack's place.
##
## Import sends one `rules.import_gauge` ([ChecksSession.import_gauge]): one undo step. The backend decides; a refusal is shown from its
## key and arguments ([method refusal_text]).

## The gauge was imported: the `rules.import_gauge` reply.
signal imported(result: Dictionary)

const WIDTH_PX := 520
const CAPTION_PX := 150
const PATTERNS := "*.dxf, *.csv"

## `func(pack: String, name: String, path: String, layer: String, make_default: bool) -> IpcEnvelope` (a coroutine). Tests replace it.
var importer: Callable

var _pack_hash := ""
var _pack_name := ""
var _intro: Label
var _path: LineEdit
var _choose: Button
var _layer: LineEdit
var _name: LineEdit
var _default: CheckBox
var _error: Label
var _file_dialog: FileDialog
var _running := false


func _init() -> void:
	title = tr("Import gauge")
	ok_button_text = tr("Import")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(func() -> void: import_gauge())


## The sentence of a refusal `error` (an envelope's `error`): the client's template of its key, else the backend's sentence
## (ADR 0019), as every refusal is shown.
static func refusal_text(error: Dictionary) -> String:
	return Messages.of_error(error)


## Opens the dialog for the pack `pack_hash` named `pack_name` (the active pack of the selected mode).
func open_for(pack_hash: String, pack_name: String) -> void:
	_pack_hash = pack_hash
	_pack_name = pack_name
	_intro.text = tr("The outline is written into “%s” as a named gauge. A built-in pack is copied into the project first.") % pack_name
	_error.visible = false
	_error.text = ""
	get_ok_button().disabled = false
	popup_centered(Vector2i(WIDTH_PX, 0))


func pack_hash() -> String:
	return _pack_hash


func path_edit() -> LineEdit:
	return _path


func layer_edit() -> LineEdit:
	return _layer


func name_edit() -> LineEdit:
	return _name


func default_box() -> CheckBox:
	return _default


func error_text() -> String:
	return _error.text if _error.visible else ""


func file_dialog() -> FileDialog:
	return _file_dialog


## Coroutine. Sends `rules.import_gauge`; on success the dialog closes and [signal imported] fires, else the refusal is shown.
func import_gauge() -> bool:
	if _running:
		return false
	if _path.text.strip_edges().is_empty() or _name.text.strip_edges().is_empty():
		_show_error(tr("Choose the outline's file and give the gauge a name."))
		return false
	_running = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await importer.call(_pack_hash, _name.text.strip_edges(), _path.text.strip_edges(), _layer.text,
		_default.button_pressed)
	_running = false
	get_ok_button().disabled = false
	if envelope == null or envelope.type != "res":
		_show_error(refusal_text(envelope.error if envelope != null else {}))
		return false
	hide()
	imported.emit(envelope.result)
	return true


func _build() -> void:
	var body := VBoxContainer.new()
	body.name = "Body"
	add_child(body)
	_intro = Label.new()
	_intro.name = "Intro"
	_intro.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_intro.custom_minimum_size.x = WIDTH_PX - 40
	body.add_child(_intro)
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("A .dxf or a .csv")
	_path.tooltip_text = tr("A DXF with the outline as a closed polyline, or a CSV of offset,height pairs in metres from the track centre and the top of rail.")
	var file_row := _row(body, tr("Outline file"), _path)
	_choose = Button.new()
	_choose.name = "Choose"
	_choose.text = tr("Choose…")
	_choose.tooltip_text = tr("Choose the outline's DXF or CSV.")
	_choose.pressed.connect(func() -> void: _file_dialog.popup_centered_ratio(0.6))
	file_row.add_child(_choose)
	_layer = LineEdit.new()
	_layer.name = "Layer"
	_layer.placeholder_text = tr("The drawing's only closed polyline")
	_layer.tooltip_text = tr("The DXF layer that holds the outline. Leave it empty when the drawing has one closed polyline.")
	_row(body, tr("DXF layer"), _layer)
	_name = LineEdit.new()
	_name.name = "GaugeName"
	_name.placeholder_text = tr("for example wide_box")
	_name.tooltip_text = tr("The gauge's name in the pack: lower-case letters, digits and underscores, starting with a letter.")
	_row(body, tr("Gauge name"), _name)
	_default = CheckBox.new()
	_default.name = "Default"
	_default.text = tr("Make it the pack's default gauge")
	_default.tooltip_text = tr("The clearance check measures against the pack's default gauge. Otherwise the gauge is kept in the pack by its name.")
	_default.button_pressed = true
	body.add_child(_default)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size.x = WIDTH_PX - 40
	_error.add_theme_color_override(&"font_color", Color(1.0, 0.45, 0.42))
	_error.visible = false
	body.add_child(_error)
	_file_dialog = FileDialog.new()
	_file_dialog.name = "ChooseOutline"
	_file_dialog.title = tr("Choose a gauge outline")
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["%s ; %s" % [PATTERNS, tr("Gauge outlines")]])
	_file_dialog.file_selected.connect(func(chosen: String) -> void:
		_path.text = chosen
		_path.tooltip_text = chosen
		if _name.text.strip_edges().is_empty():
			_name.text = suggested_name(chosen))
	add_child(_file_dialog)


## A gauge name from a file's name: lower case, other characters as `_`, starting with a letter.
static func suggested_name(path: String) -> String:
	var stem := path.get_file().get_basename().to_lower()
	var out := ""
	for index in stem.length():
		var c := stem[index]
		out += c if (c >= "a" and c <= "z") or (c >= "0" and c <= "9") else "_"
	if out.is_empty() or not (out[0] >= "a" and out[0] <= "z"):
		out = "gauge_" + out
	return out.left(40)


func _row(body: Container, caption: String, field: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = caption
	label.custom_minimum_size.x = CAPTION_PX
	row.add_child(label)
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	body.add_child(row)
	return row


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = not text.is_empty()
