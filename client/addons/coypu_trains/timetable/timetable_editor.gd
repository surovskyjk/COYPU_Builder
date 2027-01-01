class_name TimetableEditor
extends Node
## Puts the timetable editor into the app (T-311): its tab in the bottom dock, its window, and the plan it makes, which the [RunPlansEditor]
## plays. The timetables are read when the tab is first shown, and after every change while it is.

const TAB := &"timetable"
## The table's height in the dock, less in a low window.
const DOCK_PX := 400.0
const DOCK_SHARE := 0.5

## The plan `plan_id` is to be played and its diagram shown.
signal plan_made(plan_id: String)

var _shell: UiShell
var _store := TimetableStore.new()
var _panel := TimetablePanel.new()
var _page := Page.new()
var _away := VBoxContainer.new()  # what the dock shows while the panel is in its window
var _window := TimetableWindow.new()
var _read := false
var _project := ""  # the project the store's timetables are of
var _request := Callable()


func _init() -> void:
	name = "TimetableEditor"
	add_child(_store)


func setup(shell: UiShell, plan_ids: Callable) -> void:
	_shell = shell
	_request = Callable(Backend, "request")
	_store.requester = func(method: String, params: Dictionary) -> IpcEnvelope: return await _request.call(method, params)
	_panel.setup(_store)
	_panel.show_dialog().plan_ids = plan_ids
	_panel.plan_made.connect(_on_plan_made)
	_panel.window_wanted.connect(toggle_window)
	_page.name = "TimetablePage"
	_page.add_child(_panel)
	_page.window_button.pressed.connect(toggle_window)
	_build_away()
	_shell.add_bottom_tab(TAB, _page, tr("Timetable"), DOCK_PX, DOCK_SHARE)
	_shell.add_child(_window)
	_window.given_back.connect(_take_back)
	_window.save_wanted.connect(save_project)
	_panel.save_wanted.connect(save_project)
	_panel.visibility_changed.connect(_on_shown)
	EventBus.project_changed.connect(_on_project_changed)
	EventBus.runs_changed.connect(_on_runs_changed)
	Backend.document_changed.connect(_on_document_changed)


## Test seam: the Callable `(method, params) -> IpcEnvelope` the timetables are read and changed through.
func set_request_override(override: Callable) -> void:
	_request = override if override.is_valid() else Callable(Backend, "request")


func panel() -> TimetablePanel:
	return _panel


func store() -> TimetableStore:
	return _store


func window() -> TimetableWindow:
	return _window


func _on_shown() -> void:
	if not _read and _panel.is_visible_in_tree() and not Session.project_id().is_empty():
		_read = true
		_store.refresh()
		VehicleNames.read()


func _on_project_changed() -> void:
	if Session.project_id() == _project:
		return  # the same project with another name or state
	_project = Session.project_id()
	_read = false
	_store.reset()
	_on_shown()


## The runs a line names are others now, or have times again.
func _on_runs_changed() -> void:
	if _read:
		_read = false
		_on_shown()


func _on_document_changed(change: Dictionary) -> void:
	if not _read:
		return
	if _panel.is_visible_in_tree():
		_store.on_document_changed(change)
	else:
		_read = false


## Coroutine. Takes the open cell over, waits until the backend has every edit, and saves the project as Ctrl+S in the app does.
func save_project() -> void:
	_panel.grid().end_edit()
	await _store.drained()
	_shell.project_files().save_project(_window.visible)


func _on_plan_made(plan_id: String) -> void:
	if _window.visible:
		_window.close()
	plan_made.emit(plan_id)


# --- the window ---------------------------------------------------------------------------------------------------------------------------

func _build_away() -> void:
	_away.alignment = BoxContainer.ALIGNMENT_CENTER
	_away.visible = false
	var text := Label.new()
	text.text = tr("The timetable is open in its own window.")
	text.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	text.theme_type_variation = &"MutedLabel"
	_away.add_child(text)
	var back := Button.new()
	back.text = tr("Put it back here")
	back.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
	back.pressed.connect(func() -> void: _window.close())
	_away.add_child(back)
	_page.add_child(_away)


func toggle_window() -> void:
	if _window.visible:
		_window.close()
		return
	_away.visible = true
	_page.window_button.disabled = true
	_panel.set_in_window(true)
	_window.take(_panel)


func _take_back() -> void:
	_away.visible = false
	_page.window_button.disabled = false
	_panel.set_in_window(false)
	_panel.reparent(_page, false)


func window_button() -> Button:
	return _page.window_button


## The page in the bottom dock, with the button the shell puts in the row of the tabs (T-361).
class Page:
	extends MarginContainer

	var window_button := Button.new()

	func _init() -> void:
		window_button.text = "⤢ " + tr("In a window")
		window_button.tooltip_text = tr("The timetable in a window of its own, with more room")
		add_child(window_button)
		add_theme_constant_override(&"margin_top", 4)

	func tab_head() -> Control:
		return window_button
