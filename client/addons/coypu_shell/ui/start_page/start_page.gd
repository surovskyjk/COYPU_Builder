class_name StartPage
extends PanelContainer
## The card in the 3D view while no project is open (T-306): New project…, Open…, the sample, the recent projects and the manual. It
## carries out nothing itself: each button calls the File group's own command ([ProjectFiles]) or [ManualHelp]. It shows once the
## scene knows that the backend holds no project, and goes as soon as there is one.

const RECENT_SHOWN := 5
const WIDTH_PX := 380
const EDGE_PX := 24
## The run the quick start opens, part of the source code; an installed copy without it offers no sample.
const SAMPLE := "../backend/tests/fixtures/kralupy/kralupy_neratovice_092.coypu"

var sample_path := ""

## The tutorial (T-323): `func(button: Button) -> void`, given by the scene that has one. The first button for a user without a recent
## project, and the last but one for everybody else.
var _tutorial_open := Callable()

var _files: ProjectFiles
var _settings: UserSettings
var _help: ManualHelp
var _centre := Callable()
var _known := false
var _recent_box: VBoxContainer
var _new: Button
var _open: Button
var _sample: Button
var _manual: Button
var _tutorial: Button
var _hint: Label


## `centre` gives the free 3D view's rectangle in window pixels, which the card is centred in; an empty one while a page hides the view.
func setup(files: ProjectFiles, settings: UserSettings, help: ManualHelp, centre: Callable) -> void:
	_files = files
	_settings = settings
	_help = help
	_centre = centre
	sample_path = default_sample_path()
	_build()
	_files.busy_changed.connect(func(_busy: bool) -> void: refresh())
	EventBus.project_changed.connect(refresh)
	EventBus.project_state_changed.connect(refresh)
	minimum_size_changed.connect(place)
	hide()


static func default_sample_path() -> String:
	var client := ProjectSettings.globalize_path("res://")
	return "" if client.is_empty() else client.path_join(SAMPLE).simplify_path()


## The settings the recent projects are read from; the shell may be given others after it was built.
func use_settings(settings: UserSettings) -> void:
	_settings = settings
	refresh()


## The scene has asked the backend which project is open, so the card may show (never before: a project named at the start opens first).
func set_project_known() -> void:
	_known = true
	refresh()


## Whether the card belongs on screen: the project is known to be absent, and the 3D view is shown.
func wanted() -> bool:
	return _known and Session.project_id().is_empty() and (not _centre.is_valid() or (_centre.call() as Rect2).has_area())


func refresh() -> void:
	if _new == null:
		return
	_place_tutorial()  # before the page shows, which gives its first button the keys
	visible = wanted()
	if not visible:
		return
	_list_recent()
	var busy := _files.is_busy()
	for button in buttons():
		button.disabled = busy
	place()


## Every button, from top to bottom.
func buttons() -> Array[Button]:
	var out: Array[Button] = [_new, _open]
	if _tutorial.visible and _tutorial.get_index() < _new.get_index():
		out.push_front(_tutorial)
	if _sample.visible:
		out.append(_sample)
	for child in _recent_box.get_children():
		if child is Button:
			out.append(child)
	if _tutorial.visible and not out.has(_tutorial):
		out.append(_tutorial)
	out.append(_manual)
	return out


## Shows the button *Tutorial*, which calls `open` with itself (T-323).
func set_tutorial(open: Callable) -> void:
	_tutorial_open = open
	refresh()


func tutorial_button() -> Button:
	return _tutorial


func new_button() -> Button:
	return _new


func sample_button() -> Button:
	return _sample


## The tutorial's place: first, with a sentence of its own the first time, for a user who has no recent project.
func _place_tutorial() -> void:
	_tutorial.visible = _tutorial_open.is_valid()
	var newcomer := _tutorial.visible and _settings.recent_files().is_empty()
	var column := _tutorial.get_parent()
	column.move_child(_tutorial, _hint.get_index() + 1)
	if not newcomer:
		column.move_child(_tutorial, _manual.get_index() - 1)
	if newcomer and not _settings.tour_offered():
		_hint.text = tr("New here? The tutorial shows you the app in a few minutes. You can also start on your own.")
	else:
		_hint.text = tr("No project is open. Make a new one and draw its line or import it, or open one you have.")


## Centres the card in the free part of the 3D view.
func place() -> void:
	if not is_inside_tree() or not _centre.is_valid() or _new == null:
		return
	visible = wanted()
	if not visible:
		return
	reset_size()
	var free: Rect2 = _centre.call()
	position = (free.get_center() - size * 0.5).max(free.position).round()


func _build() -> void:
	name = "StartPage"
	theme_type_variation = &"PanelContainer"
	mouse_filter = Control.MOUSE_FILTER_STOP
	var margin := MarginContainer.new()
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, EDGE_PX)
	add_child(margin)
	var column := VBoxContainer.new()
	column.custom_minimum_size = Vector2(WIDTH_PX, 0)
	column.add_theme_constant_override(&"separation", 8)
	margin.add_child(column)
	var title := Label.new()
	title.text = tr("Start")
	title.theme_type_variation = &"PanelTitle"
	column.add_child(title)
	_hint = Label.new()
	var hint := _hint
	hint.name = "Hint"
	hint.text = tr("No project is open. Make a new one and draw its line or import it, or open one you have.")
	hint.theme_type_variation = ThemeText.HINT
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.custom_minimum_size = Vector2(WIDTH_PX, 0)
	column.add_child(hint)
	_tutorial = _button(column, tr("Tutorial"), tr("Learn the app by doing: short lessons that go with you step by step"), func() -> void: _tutorial_open.call(_tutorial))
	_new = _button(column, tr("New project…"), tr("Choose how the project starts: blank, from a template, or from an imported line"), func() -> void: _files.new_project())
	_open = _button(column, tr("Open…"), tr("Open a COYPU Builder project file (.coypub)"), func() -> void: _files.open_project())
	_sample = _button(column, tr("Open the sample"), tr("An 18 km railway line with a train run, as a new project"), func() -> void: _files.open_run_file(sample_path))
	_sample.visible = FileAccess.file_exists(sample_path)
	_recent_box = VBoxContainer.new()
	_recent_box.add_theme_constant_override(&"separation", 4)
	column.add_child(_recent_box)
	_manual = _button(column, tr("Manual (F1)"), tr("Open the user manual that comes with the application"), func() -> void: _help.open())


## The recent projects, newest first. A file that is gone keeps its row, marked: a click on it takes it off the list and says so.
func _list_recent() -> void:
	for child in _recent_box.get_children():
		_recent_box.remove_child(child)
		child.queue_free()
	var paths := _settings.recent_files().slice(0, RECENT_SHOWN)
	_recent_box.visible = not paths.is_empty()
	if paths.is_empty():
		return
	var heading := Label.new()
	heading.text = tr("Recent projects")
	heading.theme_type_variation = ThemeText.MUTED
	_recent_box.add_child(heading)
	var labels := ProjectFiles.recent_labels(paths)
	for index in paths.size():
		var path := paths[index]
		var gone := not FileAccess.file_exists(path)
		var row := _button(_recent_box, tr("%s (file missing)") % labels[index] if gone else labels[index], path, _open_recent.bind(path))
		row.flat = true
		if gone:
			for state: StringName in [&"font_color", &"font_hover_color", &"font_focus_color"]:
				row.add_theme_color_override(state, ThemeText.colour(self, ThemeText.WARNING))


func _open_recent(path: String) -> void:
	_files.open_recent(path)
	refresh()


func _button(parent: Container, text: String, tip: String, pressed: Callable) -> Button:
	var button := Button.new()
	button.text = text
	button.tooltip_text = tip
	button.alignment = HORIZONTAL_ALIGNMENT_LEFT
	button.clip_text = true
	button.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	button.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	button.pressed.connect(pressed)
	parent.add_child(button)
	return button


func _notification(what: int) -> void:
	if what == NOTIFICATION_THEME_CHANGED and _recent_box != null and visible:
		refresh.call_deferred()
