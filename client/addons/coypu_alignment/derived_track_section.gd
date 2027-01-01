class_name DerivedTrackSection
extends VBoxContainer
## The Inspector's section of a derived parallel track (T-178, ADR 0015 §8). It says which design the track is derived from and on which
## side, and shows its spacing rule: the spacing `d`, the widening rows, and the cant of each curve where the track has its own. Each field
## commits on Enter or on focus-out, and an edit sends the whole rule again as one `design.set_spacing_rule`. "Detach" sends
## `design.detach`, after which the track is an independent design. A refusal shows the backend's sentence under the fields and puts the
## held values back. The values come from the backend's `design.get`; nothing is computed here.
##
## The owner binds [method bind] to a Callable `(method, params) -> IpcEnvelope`, a coroutine (`Backend.request` in the application).

const CAPTION_WIDTH_PX := 120.0
const FIELD_WIDTH_PX := 110.0
const ROW_FIELD_WIDTH_PX := 64.0
## A new widening row's radius when the rule has none, and the factor on the largest radius otherwise.
const FIRST_ROW_RADIUS_M := 600.0
const NEXT_ROW_FACTOR := 2.0

var _request := Callable()
var _session: DesignSession
var _reference_name := ""
var _heading: Label
var _source: Label
var _side: Label
var _rows: VBoxContainer
var _error: Label
var _detach: Button
var _outdated: Label
var _again: Button
var _fields := {}
var _rebuilding := false
var _built := ""  # the design the rows are of
var _busy := false


func _ready() -> void:
	name = "DerivedSection"
	_heading = Label.new()
	_heading.name = "Heading"
	_heading.theme_type_variation = &"PanelTitle"
	_heading.text = tr("Parallel track")
	add_child(_heading)
	_source = Label.new()
	_source.name = "Source"
	_source.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_source)
	_side = Label.new()
	_side.name = "Side"
	add_child(_side)
	_rows = VBoxContainer.new()
	_rows.name = "Rows"
	add_child(_rows)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	add_child(_error)
	_outdated = Label.new()
	_outdated.name = "Outdated"
	_outdated.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	add_child(_outdated)
	_again = Button.new()
	_again.name = "DeriveAgain"
	_again.text = tr("Derive again")
	_again.tooltip_text = tr("Compute this track's heights again from its reference. Ctrl+Z takes it back.")
	_again.pressed.connect(func() -> void: await _on_derive_again())
	add_child(_again)
	_detach = Button.new()
	_detach.name = "Detach"
	_detach.text = tr("Detach")
	_detach.tooltip_text = tr("Make this track an independent design: it keeps its geometry, its PIs can be dragged, and it no longer follows its reference.")
	_detach.pressed.connect(_on_detach_pressed)
	add_child(_detach)
	visible = false


func bind(request: Callable) -> void:
	_request = request


## Shows the derived track of `session`, which follows the design named `reference_name`.
func show_track(session: DesignSession, reference_name: String) -> void:
	_session = session
	_reference_name = reference_name
	_build()


func clear() -> void:
	_session = null
	_build()


func source_text() -> String:
	return _source.text


func side_text() -> String:
	return _side.text


func error_text() -> String:
	return _error.text


func detach_button() -> Button:
	return _detach


## The button that derives a track of an earlier version anew; hidden for any other track.
func derive_again_button() -> Button:
	return _again


## The field of `key`: "d", "widening/<row>/max_radius_m", "widening/<row>/e_m" or "cant/<pi index>".
func field(key: String) -> NumberField:
	return _fields.get(key) as NumberField


## The button that removes widening row `row`, or that adds one with `row` = -1.
func widening_button(row: int) -> Button:
	var wanted := "AddWidening" if row < 0 else "RemoveWidening%d" % row
	return _rows.find_child(wanted, true, false) as Button


# --- the rule (pure, unit-tested) ---------------------------------------------------------------------------

## `rule` with its spacing set to `d`.
static func rule_with_d(rule: Dictionary, d: float) -> Dictionary:
	var out := _copy(rule)
	out["d"] = d
	return out


## `rule` with the value `key` ("max_radius_m" or "e_m") of widening row `row` set to `value`.
static func rule_with_widening(rule: Dictionary, row: int, key: String, value: float) -> Dictionary:
	var out := _copy(rule)
	var rows: Array = out["widening"]
	if row >= 0 and row < rows.size():
		(rows[row] as Dictionary)[key] = value
	return out


## `rule` without widening row `row`.
static func rule_without_widening(rule: Dictionary, row: int) -> Dictionary:
	var out := _copy(rule)
	var rows: Array = out["widening"]
	if row >= 0 and row < rows.size():
		rows.remove_at(row)
	return out


## `rule` with one more widening row, of no widening, for curves up to twice the largest radius it has ([constant FIRST_ROW_RADIUS_M]
## when it has none). The user then sets its values.
static func rule_with_new_widening(rule: Dictionary) -> Dictionary:
	var out := _copy(rule)
	var rows: Array = out["widening"]
	var largest := 0.0
	for row: Dictionary in rows:
		largest = maxf(largest, float(row.get("max_radius_m", 0.0)))
	var radius := FIRST_ROW_RADIUS_M if largest <= 0.0 else largest * NEXT_ROW_FACTOR
	rows.append({"max_radius_m": radius, "e_m": 0.0})
	return out


## `rule` with the track's own cant `cant_mm` at the curve of PI `pi_index`, or without one (the reference's cant is copied) for null.
static func rule_with_cant(rule: Dictionary, pi_index: int, cant_mm: Variant) -> Dictionary:
	var out := _copy(rule)
	var kept: Array = []
	for item: Dictionary in out["cant"]:
		if int(item.get("pi_index", -1)) != pi_index:
			kept.append(item)
	if cant_mm != null:
		kept.append({"pi_index": pi_index, "cant_mm": float(cant_mm)})
		kept.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a["pi_index"]) < int(b["pi_index"]))
	out["cant"] = kept
	return out


## The track's own cant at the curve of PI `pi_index`, or null when it copies the reference's.
static func cant_override(rule: Dictionary, pi_index: int) -> Variant:
	for item: Dictionary in rule.get("cant", []):
		if int(item.get("pi_index", -1)) == pi_index:
			return float(item.get("cant_mm", 0.0))
	return null


## A deep copy of `rule` with every list present, as `design.set_spacing_rule` takes it.
static func _copy(rule: Dictionary) -> Dictionary:
	var out: Dictionary = rule.duplicate(true)
	for key in ["widening", "overrides", "cant"]:
		if not (out.get(key) is Array):
			out[key] = []
	return out


# --- the section --------------------------------------------------------------------------------------------

func _build() -> void:
	var wanted := _session.design_id if _session != null else ""
	var typing := NumberField.typing_in(_fields) if wanted == _built else {}
	_built = wanted
	_rebuilding = true
	for child in _rows.get_children():
		_rows.remove_child(child)
		child.free()
	_rebuilding = false
	_fields.clear()
	visible = _session != null and _session.is_derived()
	if not visible:
		return
	ThemeText.say(_error, "")
	_source.text = tr("Derived from “%s”") % _reference_name
	var outdated := _session.outdated_mm()
	_outdated.visible = outdated > 0.0
	_again.visible = outdated > 0.0
	_outdated.text = tr("Derived by an earlier version: on grades in curves its heights are up to %s mm from those of its reference.") % Fmt.number(outdated, 0)
	_side.text = tr("Side: left") if _session.side() > 0 else tr("Side: right")
	var rule := _session.spacing_rule()
	_add_field(_rows, "d", tr("Spacing"), float(rule.get("d", 0.0)), FIELD_WIDTH_PX, 0.0, true).tooltip_text = tr(
		"The distance between the two tracks' centre lines on straights, in metres.")
	_add_caption(tr("Widening in curves"))
	var rows: Array = rule.get("widening", [])
	for index in rows.size():
		_add_widening_row(index, rows[index])
	var add := Button.new()
	add.name = "AddWidening"
	add.text = tr("Add widening row")
	add.pressed.connect(_on_add_widening)
	_rows.add_child(add)
	_add_caption(tr("Cant per curve"))
	var curves := 0
	for index in range(1, _session.pi_count() - 1):
		if _session.pi(index).get("radius") == null:
			continue
		curves += 1
		var own: Variant = cant_override(rule, index)
		var field := _add_field(_rows, "cant/%d" % index, tr("PI %d") % index, 0.0 if own == null else float(own), FIELD_WIDTH_PX, 0.0, false, 1)
		if own == null:
			field.set_blank()
		var copied := float(_session.cant_of(index).get("cant_mm", 0.0))
		field.placeholder_text = tr("%s mm") % Fmt.number(copied, 1)
		field.tooltip_text = tr("Empty: the cant of the reference's curve, %s mm. A value is this track's own cant.") % Fmt.number(copied, 1)
	if curves == 0:
		var none := Label.new()
		none.name = "NoCurves"
		none.text = tr("The track has no curves.")
		_rows.add_child(none)
	NumberField.go_on_in(_fields, typing)


func _add_caption(text: String) -> void:
	var caption := Label.new()
	caption.text = text
	caption.theme_type_variation = &"PanelTitle"
	_rows.add_child(caption)


func _add_widening_row(index: int, row: Dictionary) -> void:
	var line := HBoxContainer.new()
	line.name = "Widening%d" % index
	var radius := _add_field(line, "widening/%d/max_radius_m" % index, tr("R ≤"), float(row.get("max_radius_m", 0.0)), ROW_FIELD_WIDTH_PX, 0.0, true)
	radius.tooltip_text = tr("The row applies to curves whose radius is at most this, in metres.")
	var widening := _add_field(line, "widening/%d/e_m" % index, tr("e"), float(row.get("e_m", 0.0)), ROW_FIELD_WIDTH_PX, 0.0, false)
	widening.tooltip_text = tr("The widening added to the spacing in those curves, in metres.")
	var remove := Button.new()
	remove.name = "RemoveWidening%d" % index
	remove.text = "×"
	remove.tooltip_text = tr("Remove this row")
	remove.pressed.connect(_on_remove_widening.bind(index))
	line.add_child(remove)
	_rows.add_child(line)


func _add_field(parent: Container, key: String, caption: String, value: float, width: float, minimum: float, exclusive: bool, decimals := 3) -> NumberField:
	var row: Container = parent
	if parent == _rows:
		row = HBoxContainer.new()
		row.name = "Row_" + key.replace("/", "_")
		_rows.add_child(row)
	var label := Label.new()
	label.text = caption
	if parent == _rows:
		label.custom_minimum_size = Vector2(CAPTION_WIDTH_PX, 0.0)
		label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	row.add_child(label)
	var edit := NumberField.new()
	edit.name = "Field_" + key.replace("/", "_")
	edit.minimum = minimum
	edit.minimum_exclusive = exclusive
	edit.custom_minimum_size = Vector2(width, 0.0)
	edit.display_decimals = decimals
	edit.set_value(value)
	edit.text_submitted.connect(func(_text: String) -> void: _commit(key))
	edit.focus_exited.connect(func() -> void: _commit(key))
	row.add_child(edit)
	_fields[key] = edit
	return edit


## The rule an edit of the field `key` gives, or an empty dictionary when the field holds no new valid value.
func _rule_for(key: String) -> Dictionary:
	var number := _fields.get(key) as NumberField
	if number == null or _session == null:
		return {}
	var rule := _session.spacing_rule()
	var text := number.text.strip_edges()
	if key.begins_with("cant/"):
		var pi_index := int(key.get_slice("/", 1))
		var held: Variant = cant_override(rule, pi_index)
		if text.is_empty():
			return {} if held == null else rule_with_cant(rule, pi_index, null)
		if not number.is_valid() or (held != null and is_equal_approx(float(held), number.value())):
			return {}
		return rule_with_cant(rule, pi_index, number.value())
	if text.is_empty() or not number.is_valid():
		return {}
	if key == "d":
		return {} if is_equal_approx(float(rule.get("d", 0.0)), number.value()) else rule_with_d(rule, number.value())
	var row := int(key.get_slice("/", 1))
	var name := key.get_slice("/", 2)
	var rows: Array = rule.get("widening", [])
	if row >= rows.size() or is_equal_approx(float((rows[row] as Dictionary).get(name, 0.0)), number.value()):
		return {}
	return rule_with_widening(rule, row, name, number.value())


func _commit(key: String) -> void:
	if _rebuilding or _busy or _session == null:
		return
	var number := _fields.get(key) as NumberField
	if number != null and not number.text.strip_edges().is_empty() and not number.is_valid():
		ThemeText.say(_error, tr("Enter a number.") if not number.is_number() else tr("Enter a positive number."))
		return
	var rule := _rule_for(key)
	if not rule.is_empty():
		await _send_rule(rule)


func _on_add_widening() -> void:
	if _session != null:
		await _send_rule(rule_with_new_widening(_session.spacing_rule()))


func _on_remove_widening(row: int) -> void:
	if _session != null:
		await _send_rule(rule_without_widening(_session.spacing_rule(), row))


## Coroutine. Sends `rule` as the track's spacing rule; a refusal shows its sentence and puts the held values back.
func _send_rule(rule: Dictionary) -> void:
	if not _request.is_valid() or _session == null:
		return
	ThemeText.say(_error, "")
	_busy = true
	var envelope: IpcEnvelope = await _request.call("design.set_spacing_rule", {"design_id": _session.design_id, "rule": rule})
	_busy = false
	if envelope != null and envelope.type == "res":
		return
	ThemeText.say(_error, Messages.of_error(envelope.error) if envelope != null else tr("The calculation service did not answer."))
	_restore()


## Coroutine. The rule the track has, sent again: a track of an earlier version takes the heights of today's derivation (T-309).
func _on_derive_again() -> void:
	if _session != null and not _busy:
		await _send_rule(_session.spacing_rule())


func _on_detach_pressed() -> void:
	if not _request.is_valid() or _session == null or _busy:
		return
	ThemeText.say(_error, "")
	_busy = true
	var envelope: IpcEnvelope = await _request.call("design.detach", {"design_id": _session.design_id})
	_busy = false
	if envelope == null or envelope.type != "res":
		ThemeText.say(_error, Messages.of_error(envelope.error) if envelope != null else tr("The calculation service did not answer."))


## Puts every field back to the value the backend holds, keeping the refusal's sentence.
func _restore() -> void:
	if _session == null:
		return
	var sentence := _error.text
	_build()
	ThemeText.say(_error, sentence)
