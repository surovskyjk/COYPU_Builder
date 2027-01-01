class_name ReadoutCard
extends PanelContainer
## The readout card of a drag (T-174, contract item 4). It follows the pointer, offset so the ghost is never under it. It shows
## what `design.preview` returns, and nothing that the client computed: the length and its change, R, A, the deflection and,
## for a VPI, the grades either side and the vertical curve's length. A warning issue shows its sentence with a warning mark,
## a refused edit shows its sentence in red. The keep-chainage checkbox is sent with every edit of the drag.

signal keep_chainage_toggled(on: bool)

const OFFSET_PX := Vector2(28.0, 22.0)
const WARNING_MARK_COLOUR := ThemeText.ON_DARK_WARNING
const REFUSAL_COLOUR := ThemeText.ON_DARK_ERROR

var _title: Label
var _readouts: Label
var _issues: Label
var _mark: ColorRect
var _keep: CheckBox


func _ready() -> void:
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	z_index = 10
	var column := VBoxContainer.new()
	column.name = "Column"
	column.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(column)
	_title = Label.new()
	_title.name = "Title"
	_title.theme_type_variation = &"PanelTitle"
	column.add_child(_title)
	_readouts = Label.new()
	_readouts.name = "Readouts"
	column.add_child(_readouts)
	var issue_row := HBoxContainer.new()
	issue_row.name = "IssueRow"
	column.add_child(issue_row)
	_mark = ColorRect.new()
	_mark.name = "Mark"
	_mark.custom_minimum_size = Vector2(8.0, 8.0)
	_mark.visible = false
	issue_row.add_child(_mark)
	_issues = Label.new()
	_issues.name = "Issues"
	_issues.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_issues.custom_minimum_size = Vector2(260.0, 0.0)
	issue_row.add_child(_issues)
	_keep = CheckBox.new()
	_keep.name = "KeepChainage"
	_keep.text = tr("Keep the downstream chainage")
	_keep.toggled.connect(_on_keep_toggled)
	column.add_child(_keep)
	visible = false


## Shows the readouts of a `design.preview` reply for the PI or VPI being dragged. `kind` is &"pi" or &"vpi".
func show_preview(reply: Dictionary, kind: StringName, index: int) -> void:
	if kind == &"vpi":
		_title.text = tr("Dragging VPI %d") % index
	else:
		_title.text = tr("Dragging PI %d") % index
	_readouts.text = "\n".join(_readout_lines(reply, kind))
	var issues: Array = reply.get("issues", [])
	_show_issues(issues, bool(reply.get("feasible", true)))
	_keep.visible = true
	visible = true


## Shows a refusal's sentence, in red, as the edit's only text.
func show_refusal(sentence: String) -> void:
	_readouts.text = ""
	_issues.text = sentence
	_issues.add_theme_color_override(&"font_color", REFUSAL_COLOUR)
	_mark.visible = true
	_mark.color = REFUSAL_COLOUR
	visible = true


## Shows a title and plain lines, for a hover over a handle (the PI's R and deflection, from the design's values). Without
## `keep_chainage` the checkbox is hidden: a locked handle of a derived track (T-178) starts no edit it could apply to.
func show_lines(title: String, lines: PackedStringArray, keep_chainage: bool = true) -> void:
	_title.text = title
	_readouts.text = "\n".join(lines)
	_show_issues([], true)
	_keep.visible = keep_chainage
	visible = true


## Shows `sentences` under the lines already shown (T-188): warnings with the amber mark, or a refusal in red when `refused`.
func show_issues(sentences: PackedStringArray, refused: bool) -> void:
	var issues: Array = []
	for sentence in sentences:
		issues.append({"sentence": sentence, "severity": "error" if refused else "warning"})
	_show_issues(issues, not refused)


func hide_card() -> void:
	visible = false


func keep_chainage_shown() -> bool:
	return _keep.visible


func keep_chainage() -> bool:
	return _keep.button_pressed


## Sets the checkbox without a signal back to the owner.
func set_keep_chainage(on: bool) -> void:
	_keep.set_pressed_no_signal(on)


## The card's text, as shown: the lines of the readouts, one string.
func readout_text() -> String:
	return _readouts.text


func issue_text() -> String:
	return _issues.text


func title_text() -> String:
	return _title.text


## Moves the card beside the pointer at `screen`, kept inside `bounds` (the 3D view's size).
func follow(screen: Vector2, bounds: Vector2) -> void:
	var target := screen + OFFSET_PX
	var limit := bounds - size
	position = Vector2(clampf(target.x, 0.0, maxf(limit.x, 0.0)), clampf(target.y, 0.0, maxf(limit.y, 0.0)))


func _readout_lines(reply: Dictionary, kind: StringName) -> PackedStringArray:
	var lines := PackedStringArray()
	lines.append(tr("Length %s") % Fmt.length_m(float(reply.get("length_m", 0.0))))
	lines.append(tr("Change %s") % _signed_metres(float(reply.get("delta_m", 0.0))))
	if kind == &"pi":
		if reply.get("radius_m") != null:
			lines.append(tr("R %s") % Fmt.length_m(float(reply["radius_m"])))
		if reply.get("clothoid_a_m") != null:
			lines.append(tr("A %s") % Fmt.length_m(float(reply["clothoid_a_m"])))
		if reply.get("deflection_rad") != null:
			lines.append(tr("Deflection %s°") % Fmt.number(rad_to_deg(float(reply["deflection_rad"])), 2))
	else:
		if reply.get("grade_in") != null:
			lines.append(tr("Grade in %s %%") % Fmt.number(float(reply["grade_in"]) * 100.0, 2))
		if reply.get("grade_out") != null:
			lines.append(tr("Grade out %s %%") % Fmt.number(float(reply["grade_out"]) * 100.0, 2))
		if reply.get("vertical_curve_m") != null:
			lines.append(tr("Vertical curve %s") % Fmt.length_m(float(reply["vertical_curve_m"])))
	return lines


func _show_issues(issues: Array, feasible: bool) -> void:
	if issues.is_empty():
		_issues.text = ""
		_mark.visible = false
		return
	var sentences := PackedStringArray()
	var refused := false
	for issue: Dictionary in issues:
		sentences.append(Messages.sentence_of(issue))
		refused = refused or String(issue.get("severity", "")) == "error"
	_issues.text = "\n".join(sentences)
	_mark.visible = true
	_mark.color = REFUSAL_COLOUR if refused or not feasible else WARNING_MARK_COLOUR
	_issues.add_theme_color_override(&"font_color", _mark.color)


static func _signed_metres(value: float) -> String:
	var text := Fmt.length_m(absf(value))
	if value > 0.0:
		return "+" + text
	if value < 0.0:
		return Fmt.MINUS + text
	return text


func _on_keep_toggled(on: bool) -> void:
	keep_chainage_toggled.emit(on)
