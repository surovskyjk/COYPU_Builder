class_name IssuesStrip
extends PanelContainer
## The issues strip under the sheet (T-221 A, contract 3): the shown sheet's issues, each its key's sentence with its arguments through
## [Messages] (the backend's text reaches the screen only that way, F192), then the labels the sheet could not place with their count. A
## refused compose, and a refused command of the page, show here as one error line.

const HEIGHT_PX := 104.0

var _summary: Label
var _error: Label
var _rows: ItemList
var _issues: Array[String] = []
var _unplaced: Array[String] = []


func _init() -> void:
	name = "IssuesStrip"
	custom_minimum_size = Vector2(0.0, HEIGHT_PX)
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 2)
	add_child(column)
	_summary = Label.new()
	_summary.name = "Summary"
	_summary.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	column.add_child(_summary)
	_error = Label.new()
	_error.name = "Error"
	_error.theme_type_variation = &"ErrorLabel"
	_error.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_error.visible = false
	column.add_child(_error)
	_rows = ItemList.new()
	_rows.name = "Rows"
	_rows.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_rows.focus_mode = Control.FOCUS_ALL
	column.add_child(_rows)
	show_sheet({}, false)


## The sentence of one drawing issue: the client's template for its key with its arguments, else the issue's English `message` when it
## carries one (ADR 0019), else the key with the arguments as they came (the drawing issues of the wire carry no English yet).
static func issue_text(issue: Dictionary) -> String:
	var key := String(issue.get("key", ""))
	var args: Variant = issue.get("args")
	var named: Dictionary = args if args is Dictionary else {}
	var shown := Messages.ref_text({"key": key, "args": named, "message": issue.get("message", "")})
	return shown if not shown.is_empty() else Messages.text(key, named, fallback_text(key, named))


## The text of an issue with no template: its key, then its arguments as `name: value`, in name order.
static func fallback_text(key: String, args: Dictionary) -> String:
	if args.is_empty():
		return key
	var names := args.keys()
	names.sort()
	var parts := PackedStringArray()
	for arg_name: Variant in names:
		parts.append("%s: %s" % [str(arg_name), str(args[arg_name])])
	return "%s (%s)" % [key, ", ".join(parts)]


## Shows the issues and the unplaced labels of `composition` (empty: none shown), `busy` while it is being composed.
func show_sheet(composition: Dictionary, busy: bool) -> void:
	_issues.clear()
	_unplaced.clear()
	_rows.clear()
	var result: Dictionary = composition.get("result", {})
	for raw: Variant in result.get("issues", []):
		if raw is Dictionary:
			var line := issue_text(raw)
			_issues.append(line)
			_rows.add_item(line)
			_rows.set_item_tooltip(_rows.item_count - 1, line)
	for raw: Variant in result.get("unplaced", []):
		if raw is Dictionary:
			var label := String((raw as Dictionary).get("text", ""))
			_unplaced.append(label)
			var line := tr("Not placed: %s") % label
			_rows.add_item(line)
			_rows.set_item_tooltip(_rows.item_count - 1, line)
	if composition.is_empty():
		_summary.text = tr("Composing the sheet…") if busy else tr("No sheet shown.")
	else:
		_summary.text = tr("%s · %s") % [
			tr_n("%s issue", "%s issues", _issues.size()) % Fmt.count(_issues.size(), true),
			tr_n("%s label not placed", "%s labels not placed", _unplaced.size()) % Fmt.count(_unplaced.size(), true),
		]
		if busy:
			_summary.text = tr("%s (composing again…)") % _summary.text


## Shows `sentence` as the strip's error line; an empty one hides it.
func show_error(sentence: String) -> void:
	_error.text = sentence
	_error.tooltip_text = sentence
	_error.visible = not sentence.is_empty()


func summary_text() -> String:
	return _summary.text


func error_text() -> String:
	return _error.text if _error.visible else ""


## The issue sentences shown, in order.
func issue_lines() -> Array[String]:
	return _issues


## The unplaced labels shown, in order.
func unplaced_labels() -> Array[String]:
	return _unplaced


func rows() -> ItemList:
	return _rows
