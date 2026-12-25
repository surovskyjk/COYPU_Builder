class_name ReviewGroup
extends HBoxContainer
## The Topics group of the ribbon's Review tab (T-230, contract 1), added through [method Ribbon.add_group] after the Checks group:
## **Add topic** (from the current view), **Topics** (opens the panel, with the count of open topics), **Import BCF…** and **Export
## BCF…**, which shows the export's progress and cancels it while one runs. Its controls take no keyboard focus, as the ribbon's do not
## (T-162). The group owns no behaviour: each button emits its signal, and the editor acts.

signal add_requested()
signal topics_requested()
signal import_requested()
signal export_requested()

var _add := Button.new()
var _topics := Button.new()
var _import := Button.new()
var _export := Button.new()
var _open := 0
var _exporting := false
var _progress := Vector2i(0, -1)
var _compact := false
var _panel_shown := false


func _init() -> void:
	name = "ReviewTopics"
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	for entry: Array in [[_add, "AddTopic", add_requested], [_topics, "Topics", topics_requested],
			[_import, "ImportBcf", import_requested], [_export, "ExportBcf", export_requested]]:
		var button: Button = entry[0]
		button.name = entry[1]
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.pressed.connect((entry[2] as Signal).emit)
		add_child(button)
	_topics.toggle_mode = true
	_refresh()


func add_button() -> Button:
	return _add


func topics_button() -> Button:
	return _topics


func import_button() -> Button:
	return _import


func export_button() -> Button:
	return _export


## The ribbon's compact style (Sandbox): shorter labels.
func set_compact(compact: bool) -> void:
	_compact = compact
	_refresh()


func is_compact() -> bool:
	return _compact


## The count of open topics on the Topics button.
func set_open_count(count: int) -> void:
	_open = count
	_refresh()


## Whether the panel is shown: the Topics button is pressed while it is.
func set_panel_shown(shown: bool) -> void:
	_panel_shown = shown
	_topics.set_pressed_no_signal(shown)


## The export's state: while one runs, Export BCF… reads "Cancel" with its progress, and a press cancels it.
func set_export_state(exporting: bool, progress: Vector2i) -> void:
	_exporting = exporting
	_progress = progress
	_refresh()


func _refresh() -> void:
	_add.text = tr("Add topic", "compact ribbon") if _compact else tr("Add topic")
	_add.tooltip_text = tr("Add topic\nA review topic of the current view: its camera, its picture and the selection.")
	_topics.text = tr("Topics %s") % Fmt.count(_open)
	_topics.tooltip_text = tr("Topics\nShow the review topics: %s open.") % Fmt.count(_open)
	_import.text = tr("Import", "compact ribbon") if _compact else tr("Import BCF…")
	_import.tooltip_text = tr("Import BCF…\nMerge the topics, comments and viewpoints of a BCF 3.0 file. One undo removes the import.")
	if _exporting:
		_export.text = tr("Cancel %s/%s") % [Fmt.count(_progress.x), Fmt.count(_progress.y)] if _progress.y >= 0 else tr("Cancel")
		_export.tooltip_text = tr("The BCF export is running; cancel leaves no file")
	else:
		_export.text = tr("Export", "compact ribbon") if _compact else tr("Export BCF…")
		_export.tooltip_text = tr("Export BCF…\nWrite the topics, and the open check issues if you choose, to a BCF 3.0 file.")
