class_name ReferencesUi
extends Node
## The references in the shell (T-312, ADR 0032): one [ReferenceStore], the References window, "Pack project…", the status bar's notice
## of a reference that changed or is not found, and the "References…" button of the Data sources popover. The shell owns one and places the
## two buttons; [method setup] ties it to the panels, the import dialog and the settings.

## A reload took a file that brought changes: the shell opens the change report of the source.
signal changes_requested(source_id: String)

const NAMED_IN_TOOLTIP := 5

var _store := ReferenceStore.new()
var _panel := ReferencesPanel.new(_store)
var _pack := PackDialog.new(_store)
var _notice := Button.new()
var _popover_button := Button.new()


func _init() -> void:
	name = "References"
	_notice.name = "StatusReferences"
	_notice.flat = true
	_notice.focus_mode = Control.FOCUS_NONE  # as the status bar's other buttons
	_notice.visible = false
	_notice.pressed.connect(open_first_in_trouble)
	_popover_button.name = "OpenReferences"
	_popover_button.text = tr("References…")
	_popover_button.tooltip_text = tr("All sources of the project: where their files are, their size, and whether they changed")


func _ready() -> void:
	add_child(_store)
	_store.changed.connect(_show_notice)
	_store.reloaded.connect(_on_reloaded)
	_panel.pack_requested.connect(open_pack)
	_pack.packed.connect(func(_result: Dictionary, summary: String) -> void: EventBus.status_message.emit(summary))


## Ties the references to `shell`, once its panels and dialogs exist. The windows are the shell's own children: a theme does not reach a
## window through a plain node.
func setup(shell: UiShell) -> void:
	shell.add_child(_panel)
	shell.add_child(_pack)
	shell.layers_panel().bind_references(_store)
	shell.layers_panel().reference_requested.connect(open)
	shell.inspector_panel().bind_references(_store)
	shell.inspector_panel().reference_requested.connect(open)
	shell.import_dialog().bind_references(_store)
	shell.settings_dialog().bind_references(_store)
	var save := func() -> void: shell.project_files().save_project(true)
	shell.import_dialog().storage_box().save_requested.connect(save)
	_panel.save_requested.connect(save)
	_panel.folders_requested.connect(func() -> void:
		shell.open_settings()
		shell.settings_dialog().show_roots())
	_popover_button.pressed.connect(func() -> void:
		shell.close_data_sources()
		open())


func store() -> ReferenceStore:
	return _store


func panel() -> ReferencesPanel:
	return _panel


func pack_dialog() -> PackDialog:
	return _pack


## The status bar's notice: hidden while every reference is as it was read.
func notice() -> Button:
	return _notice


func popover_button() -> Button:
	return _popover_button


## The windows of the references, for the shell's rules about open windows.
func windows() -> Array[Window]:
	return [_panel, _pack]


## Opens the References window, at the reference of `source_id` when one is named.
func open(source_id := "") -> void:
	_panel.open(source_id)


## Opens the References window at the first reference that asks for something.
func open_first_in_trouble() -> void:
	var troubled := _troubled()
	open(String(troubled[0].get("source_id", "")) if not troubled.is_empty() else "")


func open_pack() -> void:
	_pack.open()


func close() -> void:
	_panel.hide()
	_pack.hide()


## The storage line of a source for the Data sources popover, or "".
func line_of(source_id: String) -> String:
	var entry := _store.reference(source_id)
	return ReferenceText.line(entry) if not entry.is_empty() else ""


## Gives the notice the metrics of the status `label`, in the theme's warning colour.
func style_notice(label: Label) -> void:
	UiShell._apply_status_label_metrics(_notice, label)
	for colour: StringName in [&"font_color", &"font_pressed_color", &"font_focus_color"]:
		_notice.add_theme_color_override(colour, ThemeText.colour(label, ThemeText.WARNING))


func _troubled() -> Array[Dictionary]:
	return _store.references().filter(func(entry: Dictionary) -> bool:
		return String(entry.get("storage", "")) == ReferenceText.LINKED and String(entry.get("state", "")) in ReferenceText.TROUBLED)


func _show_notice() -> void:
	var changed := _store.count_in([ReferenceText.CHANGED])
	var lost := _store.count_in(ReferenceText.LOST)
	_notice.text = ReferenceText.notice(changed, lost)
	_notice.visible = not _notice.text.is_empty()
	var lines := PackedStringArray()
	var troubled := _troubled()
	for entry in troubled.slice(0, NAMED_IN_TOOLTIP):
		lines.append("%s: %s" % [String(entry.get("name", "")), ReferenceText.state(entry)])
	if troubled.size() > NAMED_IN_TOOLTIP:
		lines.append("…")
	lines.append(tr("Click to open the references."))
	_notice.tooltip_text = "\n".join(lines)


func _on_reloaded(source_id: String, result: Dictionary) -> void:
	if int(result.get("added", 0)) + int(result.get("changed", 0)) + int(result.get("removed", 0)) == 0:
		return
	if (result.get("warnings", []) as Array).is_empty():
		_panel.hide()  # the change report leads through the 3D view, which the window would cover
	changes_requested.emit(source_id)
