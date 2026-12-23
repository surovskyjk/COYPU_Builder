class_name CsvDesignDialog
extends ConfirmationDialog
## Import CSV… and Export CSV… of the Construct tab (T-176, `docs/data-contracts/design-csv.md`): a file of PIs, a file of VPIs,
## or both. An import without a design makes a new one (`design.import_csv`); with the selected design it replaces that design's
## PIs or VPIs, as one change that Ctrl+Z undoes. An export writes the selected design (`design.export_csv`) in the order the user
## picks. The backend reads and writes the files; the client never parses one. A refused file shows the backend's lines, one per
## refused line of the file, under the fields, and the dialog stays open.

## The backend did the import or the export: `result` is its reply, `summary` the status line.
signal done(method: String, result: Dictionary, summary: String)

const MODE_IMPORT := &"import"
const MODE_EXPORT := &"export"
const ORDER_PROJECT := ""
const ORDERS: Array[String] = [ORDER_PROJECT, "EN", "NE"]
const CSV_EXTENSION := ".csv"
const ERROR_LINES := 12

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _mode: StringName = MODE_IMPORT
var _design_id := ""
var _pis: LineEdit
var _vpis: LineEdit
var _into: CheckBox
var _order: OptionButton
var _order_row: Control
var _error: Label
var _picker: FileDialog
var _picking_for: LineEdit
var _busy := false


func _init() -> void:
	min_size = Vector2i(640, 0)
	exclusive = true
	dialog_hide_on_ok = false
	cancel_button_text = tr("Cancel")
	_build()
	confirmed.connect(_on_confirmed)


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## `path` with `.csv` added when it has no such extension, or "" for an empty path.
static func csv_path(path: String) -> String:
	var trimmed := path.strip_edges()
	if trimmed.is_empty():
		return ""
	return trimmed if trimmed.get_extension().to_lower() == "csv" else trimmed + CSV_EXTENSION


## The params of `design.import_csv`, or `{"error": sentence}`. `form` holds `pis_path`, `vpis_path`, `design_id` ("" for a new
## design) and `into` (whether to replace the PIs and VPIs of `design_id`).
static func import_params(form: Dictionary) -> Dictionary:
	var pis := csv_path(String(form.get("pis_path", "")))
	var vpis := csv_path(String(form.get("vpis_path", "")))
	var design_id := String(form.get("design_id", ""))
	var into := bool(form.get("into", false)) and not design_id.is_empty()
	if pis.is_empty() and vpis.is_empty():
		return {"error": TranslationServer.translate("Choose a file of PIs, a file of VPIs, or both.")}
	if not into and pis.is_empty():
		return {"error": TranslationServer.translate("A new design needs a file of PIs.")}
	var params := {}
	if into:
		params["design_id"] = design_id
	if not pis.is_empty():
		params["pis_path"] = pis
	if not vpis.is_empty():
		params["vpis_path"] = vpis
	return {"params": params}


## The params of `design.export_csv`, or `{"error": sentence}`. `form` holds `pis_path`, `vpis_path`, `design_id` and `order`
## ("" for the project CRS's own order, "EN" or "NE").
static func export_params(form: Dictionary) -> Dictionary:
	var design_id := String(form.get("design_id", ""))
	if design_id.is_empty():
		return {"error": TranslationServer.translate("Select a design to export first.")}
	var pis := csv_path(String(form.get("pis_path", "")))
	var vpis := csv_path(String(form.get("vpis_path", "")))
	if pis.is_empty() and vpis.is_empty():
		return {"error": TranslationServer.translate("Choose where to write the PIs, the VPIs, or both.")}
	var params := {"design_id": design_id}
	if not pis.is_empty():
		params["pis_path"] = pis
	if not vpis.is_empty():
		params["vpis_path"] = vpis
	var order := String(form.get("order", ORDER_PROJECT))
	if not order.is_empty():
		params["order"] = order
	return {"params": params}


## The status line of a finished import or export.
static func summary_of(method: String, result: Dictionary) -> String:
	if method == "design.export_csv":
		return TranslationServer.translate("Exported the design to CSV")
	if bool(result.get("created", false)):
		var pis := int(result.get("pi_count", 0))
		var vpis := int(result.get("vpi_count", 0))
		return TranslationServer.translate("Imported a design with %s and %s") % [
			TranslationServer.translate_plural("%s PI", "%s PIs", pis) % Fmt.count(pis),
			TranslationServer.translate_plural("%s VPI", "%s VPIs", vpis) % Fmt.count(vpis)]
	return TranslationServer.translate("Replaced the PIs and VPIs from CSV")


# --- the dialog --------------------------------------------------------------------------------------------

## Opens the dialog for an import. `design_id` is the selected design ("" for none): the import can replace its PIs and VPIs.
func open_import(design_id: String) -> void:
	_mode = MODE_IMPORT
	_design_id = design_id
	title = tr("Import a design from CSV")
	ok_button_text = tr("Import")
	_into.visible = true
	_into.disabled = design_id.is_empty()
	_into.button_pressed = not design_id.is_empty()
	_order_row.visible = false
	_show()


## Opens the dialog for an export of the design `design_id`.
func open_export(design_id: String) -> void:
	_mode = MODE_EXPORT
	_design_id = design_id
	title = tr("Export the design to CSV")
	ok_button_text = tr("Export")
	_into.visible = false
	_order_row.visible = true
	_order.select(0)
	_show()


func mode() -> StringName:
	return _mode


func pis_field() -> LineEdit:
	return _pis


func vpis_field() -> LineEdit:
	return _vpis


func into_check() -> CheckBox:
	return _into


func order_choice() -> OptionButton:
	return _order


func error_text() -> String:
	return _error.text


## The form as the fields hold it.
func form() -> Dictionary:
	return {
		"pis_path": _pis.text,
		"vpis_path": _vpis.text,
		"design_id": _design_id,
		"into": _into.button_pressed,
		"order": ORDERS[maxi(_order.selected, 0)],
	}


## Coroutine. Sends the request the form gives. True when the backend did it; a refusal shows its lines and keeps the dialog.
func submit() -> bool:
	if _busy:
		return false
	var built := import_params(form()) if _mode == MODE_IMPORT else export_params(form())
	if built.has("error"):
		_show_error(String(built["error"]))
		return false
	var method := "design.import_csv" if _mode == MODE_IMPORT else "design.export_csv"
	_busy = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await requester.call(method, built["params"])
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
	done.emit(method, envelope.result, summary_of(method, envelope.result))
	return true


func _show() -> void:
	_show_error("")
	popup_centered(Vector2i(640, 0))


func _show_error(text: String) -> void:
	var lines := text.split("\n")
	if lines.size() > ERROR_LINES:
		lines = lines.slice(0, ERROR_LINES)
		lines.append("…")
	_error.text = "\n".join(lines)
	_error.visible = not text.is_empty()


func _on_confirmed() -> void:
	submit()


func _build() -> void:
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	_pis = _file_row(box, tr("PIs file"), tr("id, e, n, radius, l_in, l_out, kind_in, kind_out, cant_mm"))
	_vpis = _file_row(box, tr("VPIs file"), tr("id, station, height, radius"))
	_into = CheckBox.new()
	_into.name = "Into"
	_into.text = tr("Replace the PIs and VPIs of the selected design")
	box.add_child(_into)
	var order_row := HBoxContainer.new()
	order_row.name = "OrderRow"
	var order_label := Label.new()
	order_label.text = tr("Coordinate order")
	order_label.custom_minimum_size.x = 140.0
	order_row.add_child(order_label)
	_order = OptionButton.new()
	_order.name = "Order"
	_order.add_item(tr("As the project CRS"))
	_order.add_item(tr("E, N"))
	_order.add_item(tr("N, E"))
	_order.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	order_row.add_child(_order)
	box.add_child(order_row)
	_order_row = order_row
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapped label with no width asks for one word per line, which would make the dialog as tall as the screen.
	_error.custom_minimum_size.x = 640 - 48
	_error.add_theme_color_override(&"font_color", Color(1.0, 0.55, 0.45))
	_error.visible = false
	box.add_child(_error)
	_picker = FileDialog.new()
	_picker.access = FileDialog.ACCESS_FILESYSTEM
	_picker.use_native_dialog = true
	_picker.add_filter("*.csv", tr("CSV file"))
	_picker.file_selected.connect(_on_file_picked)
	add_child(_picker)


func _file_row(box: VBoxContainer, label_text: String, hint: String) -> LineEdit:
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = label_text
	label.custom_minimum_size.x = 140.0
	row.add_child(label)
	var field := LineEdit.new()
	field.name = label_text.replace(" ", "")
	field.placeholder_text = hint
	field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(field)
	var browse := Button.new()
	browse.text = tr("Browse…")
	browse.pressed.connect(_browse.bind(field))
	row.add_child(browse)
	box.add_child(row)
	return field


func _browse(field: LineEdit) -> void:
	_picking_for = field
	_picker.file_mode = FileDialog.FILE_MODE_OPEN_FILE if _mode == MODE_IMPORT else FileDialog.FILE_MODE_SAVE_FILE
	_picker.title = tr("Choose a CSV file")
	_picker.popup_file_dialog()


func _on_file_picked(path: String) -> void:
	if _picking_for != null:
		_picking_for.text = path
