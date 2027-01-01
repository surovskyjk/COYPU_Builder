class_name ReviewGroup
extends HBoxContainer
## The commands of the ribbon's menu Topics ▾ (T-230, contract 1; one menu since T-347): **Topics** (opens the panel, with the count of
## open topics), **Add topic** (from the current view), **Import BCF…** and **Export BCF…**, which shows the export's progress and cancels it
## while one runs. The group owns no behaviour: each button emits its signal, and the editor acts.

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
var _panel_shown := false


func _init() -> void:
	name = "ReviewTopics"
	for entry: Array in [[_add, "AddTopic", add_requested, "add"], [_topics, "Topics", topics_requested, "radial_topic"],
			[_import, "ImportBcf", import_requested, "import_sources"], [_export, "ExportBcf", export_requested, "drawing_export"]]:
		var button: Button = entry[0]
		button.name = entry[1]
		button.theme_type_variation = &"RibbonButton"
		button.focus_mode = Control.FOCUS_NONE
		button.icon = Ribbon.load_icon(entry[3])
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


## The buttons by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	return {&"review.topics": _topics, &"review.add_topic": _add, &"review.bcf_import": _import, &"review.bcf_export": _export}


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
	_add.text = tr("Add topic")
	_add.tooltip_text = tr("Add topic\nA review topic of the current view: its camera, its picture and the selection.")
	_topics.text = tr("Topics %s") % Fmt.count(_open)
	_topics.tooltip_text = tr("Topics\nShow the review topics: %s open.") % Fmt.count(_open)
	_import.text = tr("Import BCF…")
	_import.tooltip_text = tr("Import BCF…\nMerge the topics, comments and viewpoints of a BCF 3.0 file. One undo removes the import.")
	if _exporting:
		_export.text = tr("Cancel %s/%s") % [Fmt.count(_progress.x), Fmt.count(_progress.y)] if _progress.y >= 0 else tr("Cancel")
		_export.tooltip_text = tr("The BCF export is running; cancel leaves no file")
	else:
		_export.text = tr("Export BCF…")
		_export.tooltip_text = tr("Export BCF…\nWrite the topics, and the open check issues if you choose, to a BCF 3.0 file.")
