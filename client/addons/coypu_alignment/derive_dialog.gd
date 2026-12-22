class_name DeriveDialog
extends ConfirmationDialog
## Derive design… (T-256, ADR 0015 §7): derives an editable design from an imported alignment within a position tolerance the user
## picks: 1 mm (the default), 5, 10 or 50 mm, or another value up to 100 mm. The backend compares the design with the import and
## stores it only when every deviation is inside the tolerance. The dialog sends `design.derive` with `pos_tol_m` and an equal
## `sta_tol_m`, and `sta_rel` and `h_tol_m` scaled from their defaults by the same factor. A refusal, or a derivation the backend
## could not store, shows its sentences under the choice and keeps the dialog open, so a larger tolerance can be tried.

## The backend stored the design `design_id`; `result` is its `design.derive` reply.
signal derived(design_id: String, result: Dictionary)

## The tolerances the choice offers, in millimetres; the last item of the choice is Other, whose value is typed.
const CHOICES_MM: Array[float] = [1.0, 5.0, 10.0, 50.0]
const DEFAULT_MM := 1.0
const MAX_MM := 100.0
const MIN_MM := 0.1
## The defaults that scale with the tolerance (`coypu_design.alignment.derive`), and their caps (contract 2).
const STA_REL_DEFAULT := 1e-7
const STA_REL_CAP := 0.01
const H_TOL_DEFAULT_M := 1e-4
const H_TOL_CAP_M := 0.05
const ERROR_LINES := 12

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = func(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)

var _alignment_id := ""
var _choice: OptionButton
var _other: SpinBox
var _other_row: Control
var _error: Label
var _busy := false


func _init() -> void:
	title = tr("Derive design")
	min_size = Vector2i(520, 0)
	exclusive = true
	dialog_hide_on_ok = false
	ok_button_text = tr("Derive")
	cancel_button_text = tr("Cancel")
	_build()
	confirmed.connect(_on_confirmed)


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## The params of `design.derive` for `alignment_id` within `tolerance_mm`, or `{"error": sentence}`. The station tolerance equals the
## position tolerance; `sta_rel` and `h_tol_m` are their defaults times the tolerance over 1 mm, capped at 0.01 and 50 mm.
static func derive_params(alignment_id: String, tolerance_mm: float) -> Dictionary:
	if alignment_id.is_empty():
		return {"error": TranslationServer.translate("Select an imported alignment to derive a design from.")}
	if not is_finite(tolerance_mm) or tolerance_mm <= 0.0 or tolerance_mm > MAX_MM:
		return {"error": TranslationServer.translate("The tolerance must be above 0 mm and at most 100 mm.")}
	var factor := tolerance_mm / DEFAULT_MM
	var metres := tolerance_mm / 1000.0
	return {"params": {
		"alignment_id": alignment_id,
		"pos_tol_m": metres,
		"sta_tol_m": metres,
		"sta_rel": minf(STA_REL_DEFAULT * factor, STA_REL_CAP),
		"h_tol_m": minf(H_TOL_DEFAULT_M * factor, H_TOL_CAP_M),
	}}


## The sentences of a derivation the backend could not store: its report's sentences, then its element lines.
static func report_text(report: Dictionary) -> String:
	var lines := PackedStringArray()
	for key in ["unrepresented", "element_report"]:
		for line in report.get(key, []):
			lines.append(String(line))
	if lines.is_empty():
		return TranslationServer.translate("This alignment cannot be expressed as a design.")
	return "\n".join(lines)


# --- the dialog --------------------------------------------------------------------------------------------

## Opens the dialog for the imported alignment `alignment_id`, at the default tolerance.
func open_for(alignment_id: String) -> void:
	_alignment_id = alignment_id
	_choice.select(CHOICES_MM.find(DEFAULT_MM))
	_other.value = DEFAULT_MM
	_other_row.visible = false
	_show_error("")
	popup_centered(Vector2i(520, 0))


func alignment_id() -> String:
	return _alignment_id


func choice() -> OptionButton:
	return _choice


func other_field() -> SpinBox:
	return _other


func error_text() -> String:
	return _error.text


## The tolerance the form holds, in millimetres: the chosen one, or the typed one when Other is chosen.
func tolerance_mm() -> float:
	var index := _choice.selected
	if index >= 0 and index < CHOICES_MM.size():
		return CHOICES_MM[index]
	return float(_other.value)


## Picks the choice at `index` (the last is Other), as a click on it would.
func choose(index: int) -> void:
	_choice.select(index)
	_on_chosen(index)


## Coroutine. Sends `design.derive` for the form. True when the backend stored the design; otherwise the reason stays in the dialog.
func submit() -> bool:
	if _busy:
		return false
	var built := derive_params(_alignment_id, tolerance_mm())
	if built.has("error"):
		_show_error(String(built["error"]))
		return false
	_busy = true
	get_ok_button().disabled = true
	var envelope: IpcEnvelope = await requester.call("design.derive", built["params"])
	_busy = false
	get_ok_button().disabled = false
	if envelope == null or envelope.type != "res":
		var message := tr("The design could not be derived.")
		if envelope != null and not Messages.of_error(envelope.error).is_empty():
			message = Messages.of_error(envelope.error)
		_show_error(message)
		return false
	var result: Dictionary = envelope.result
	if not bool(result.get("stored", false)):
		_show_error(report_text(result.get("report", {})))
		return false
	_show_error("")
	hide()
	derived.emit(String(result.get("design_id", "")), result)
	return true


func _show_error(text: String) -> void:
	var lines := text.split("\n")
	if lines.size() > ERROR_LINES:
		lines = lines.slice(0, ERROR_LINES)
		lines.append("…")
	_error.text = "\n".join(lines)
	_error.visible = not text.is_empty()


func _on_confirmed() -> void:
	submit()


func _on_chosen(index: int) -> void:
	_other_row.visible = index == CHOICES_MM.size()


func _build() -> void:
	var box := VBoxContainer.new()
	box.add_theme_constant_override(&"separation", 8)
	add_child(box)
	var intro := Label.new()
	intro.text = tr("The design is kept only when it stays within the tolerance of the import everywhere. The import itself is kept.")
	intro.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	intro.custom_minimum_size.x = 520 - 48
	box.add_child(intro)
	var row := HBoxContainer.new()
	var label := Label.new()
	label.text = tr("Position tolerance")
	label.custom_minimum_size.x = 160.0
	row.add_child(label)
	_choice = OptionButton.new()
	_choice.name = "Tolerance"
	for value_mm: float in CHOICES_MM:
		_choice.add_item(tr("%s mm") % Fmt.number(value_mm, 0))
	_choice.add_item(tr("Other…"))
	_choice.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_choice.item_selected.connect(_on_chosen)
	row.add_child(_choice)
	box.add_child(row)
	var other_row := HBoxContainer.new()
	other_row.name = "OtherRow"
	var other_label := Label.new()
	other_label.text = tr("Tolerance (mm)")
	other_label.custom_minimum_size.x = 160.0
	other_row.add_child(other_label)
	_other = SpinBox.new()
	_other.name = "Other"
	_other.min_value = MIN_MM
	_other.max_value = MAX_MM
	_other.step = 0.1
	_other.value = DEFAULT_MM
	_other.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	other_row.add_child(_other)
	box.add_child(other_row)
	_other_row = other_row
	_other_row.visible = false
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	# A wrapped label with no width asks for one word per line, which would make the dialog as tall as the screen.
	_error.custom_minimum_size.x = 520 - 48
	_error.add_theme_color_override(&"font_color", Color(1.0, 0.55, 0.45))
	_error.visible = false
	box.add_child(_error)
