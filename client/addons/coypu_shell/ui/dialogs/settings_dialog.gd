class_name SettingsDialog
extends AcceptDialog
## "Settings..." (T-140): a list of pages on the left and the chosen page beside it (T-363). Changes apply as they are made: the shell
## listens to the signals and stores them through [UserSettings], so the window only has a Close button. What is asked for from elsewhere,
## such as the named folders, opens on its page ([method reveal]).
##
## T-236 B: the page Other programs holds the program files of Blender and FFmpeg, which offline rendering uses. They are kept in the
## settings bound with [method bind_programs].

## The user chose an anti-aliasing count (0, 2, 4 or 8), or switched temporal anti-aliasing on or off (T-144 A).
signal msaa_selected(samples: int)
## The Sun row's time was chosen (T-234): an ISO 8601 UTC time, which the shell sends to the project's sun.utc setting.
signal sun_time_chosen(utc: String)
signal taa_toggled(on: bool)
## The user changed one Diagnostics limit (T-144 C): the mode, the key (see [constant UserSettings.DIAGNOSTIC_LIMIT_KEYS]) and the value.
signal diagnostics_limit_changed(mode: String, key: String, value: float)
## The user kept an OpenStreetMap (Overpass) server address that [method UserSettings.overpass_refusal] accepts (T-154 C). An empty
## address is the default server.
signal overpass_endpoint_changed(endpoint: String)
## The user kept a program's path (T-236 B): `program` is [constant PROGRAM_BLENDER] or [constant PROGRAM_FFMPEG], `path` an absolute
## path, or "" to let the backend look for the program itself.
signal program_path_changed(program: String, path: String)

const PROGRAM_BLENDER := "blender"
const PROGRAM_FFMPEG := "ffmpeg"

const DIAGNOSTIC_KEY_STEPS := {"cant_mm": 1.0, "min_radius_m": 1.0, "gradient_permille": 0.5}
## The visible part of a page: the rest scrolls, so the dialog fits a 1280 by 680 window (T-154 C).
const PAGE_SIZE := Vector2(700, 490)
const LIST_PX := 190.0
const PAGE_LOOK := &"look"
const PAGE_VIEW := &"view"
const PAGE_SUN := &"sun"
const PAGE_VR := &"vr"
const PAGE_LIMITS := &"limits"
const PAGE_FOLDERS := &"folders"
const PAGE_MAPS := &"maps"
const PAGE_PROGRAMS := &"programs"
const PAGES: Array[StringName] = [
	PAGE_LOOK, PAGE_VIEW, PAGE_SUN, PAGE_VR, PAGE_LIMITS, PAGE_FOLDERS, PAGE_MAPS, PAGE_PROGRAMS]

var _list := ItemList.new()
var _pages := {}  # page -> VBoxContainer
var _page := PAGE_LOOK
var _kept := Label.new()  # where the page's choices are kept
var _look_rows := LookRows.new()  # T-362
var _msaa: OptionButton
var _sun_time: LineEdit
var _sun_status: Label
var _taa: CheckBox
var _limit_fields := {}  # "<mode>/<key>" -> NumberField (T-144 C)
var _mode_labels := {}  # mode -> the row's name Label, marked "(in use)" for the drawn alignment (T-144 C)
var _bold_font: FontVariation  # the bold of the marked row's name (T-144 C)
var _body: ScrollContainer  # the settings, scrolled when the window is short (T-154 C)
var _overpass_field: LineEdit  # the Overpass server address (T-154 C)
var _overpass_refusal: Label  # why a typed address is not kept; it never repeats the address
var _rules_date: RulesDateRow  # T-289: the project's date for the rules
var _distance := DrawDistanceBox.new()  # T-340: how far each mode draws
var _vr: VrSettingsRow  # T-313: the choices of VR
var _roots := ReferenceRootsBox.new()  # T-312: the named folders of this computer
var _program_fields := {}  # T-236 B: program -> the LineEdit of its path
var _program_refusal: Label  # T-236 B: why a typed program path is not kept
var _program_dialog: FileDialog  # T-236 B: picks a program file
var _program_picking := ""  # the program whose file the dialog picks
var _program_settings: UserSettings  # T-236 B: the settings the program paths are kept in ([method bind_programs])


func _init() -> void:
	title = tr("Settings")
	ok_button_text = tr("Close")
	exclusive = false  # an exclusive window blocks the close button of the main window
	OutsidePress.guard(self)
	_build()
	show_page(PAGE_LOOK)
	about_to_popup.connect(_focus_list, CONNECT_DEFERRED)


## The arrows choose a page at once; whoever opened the window at a field keeps the focus there.
func _focus_list() -> void:
	var owner_now := gui_get_focus_owner()
	if visible and (owner_now == null or owner_now == get_ok_button()):
		_list.grab_focus(true)


## The name of each page, as the list shows it.
static func page_names() -> Dictionary:
	return {
		PAGE_LOOK: TranslationServer.translate("Appearance"), PAGE_VIEW: TranslationServer.translate("3D view"),
		PAGE_SUN: TranslationServer.translate("Sun"), PAGE_VR: TranslationServer.translate("VR"),
		PAGE_LIMITS: TranslationServer.translate("Diagnostics limits"), PAGE_FOLDERS: TranslationServer.translate("Named folders"),
		PAGE_MAPS: TranslationServer.translate("Online maps"), PAGE_PROGRAMS: TranslationServer.translate("Other programs"),
	}


func show_page(page: StringName) -> void:
	if not _pages.has(page):
		return
	_page = page
	_list.select(PAGES.find(page))
	for other: StringName in _pages:
		(_pages[other] as Control).visible = other == page
	_body.scroll_vertical = 0
	match page:
		PAGE_SUN:
			_kept.text = tr("Kept with the project.")
		PAGE_LIMITS:
			_kept.text = tr("Kept on this computer. The date for rules is kept with the project.")
		_:
			_kept.text = tr("Applies at once. Kept on this computer, not in the project.")


func current_page() -> StringName:
	return _page


func page_list() -> ItemList:
	return _list


## Opens the page that holds `control` and scrolls to it.
func reveal(control: Control) -> void:
	for page: StringName in _pages:
		if (_pages[page] as Control).is_ancestor_of(control):
			show_page(page)
			_body.ensure_control_visible.call_deferred(control)


## The rows of the page Appearance, the same as in the ribbon's menu (T-362).
func look_rows() -> LookRows:
	return _look_rows


## The languages by code, each under its own name, so that a user who cannot read the present one finds theirs.
static func language_names() -> Dictionary:
	return {
		UserSettings.LANGUAGE_SYSTEM: TranslationServer.translate("As the system"),
		"en": "English",
		"cs": "Čeština",
		"de": "Deutsch",
	}


## What is said beside the choice `code` (T-307, T-362).
static func language_note_for(code: String) -> String:
	var note: String = TranslationServer.translate("A change of the language shows after the next start.")
	if code != UserSettings.started_language():
		note = TranslationServer.translate("Close COYPU Builder and start it again to change the language.")
	if UserSettings.PARTLY_ENGLISH_LANGUAGES.has(_shown_language(code)):
		note += "\n" + TranslationServer.translate("In German, the library's names, the reports, the drawings and the manual are in English.")
	return note


## The language the choice `code` gives the interface (T-356): the system's own is the one that shows now when the app started with it.
static func _shown_language(code: String) -> String:
	if code != UserSettings.LANGUAGE_SYSTEM:
		return code
	return (TranslationServer.get_locale() if UserSettings.started_language() == code else OS.get_locale()).left(2)


## The Sun page (T-234): the sun time in UTC with its Set button, and the sun's answer. The time is saved through the
## shell (`project.set_setting`, key `sun.utc`); the answer is shown with [method show_sun].
func _build_sun(grid: GridContainer) -> void:
	var time_label := Label.new()
	time_label.text = tr("Sun time (UTC)")
	grid.add_child(time_label)
	var time_row := HBoxContainer.new()
	time_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_sun_time = LineEdit.new()
	_sun_time.placeholder_text = tr("2026-06-21T11:00:00Z")
	_sun_time.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_sun_time.text_submitted.connect(func(_text: String) -> void: choose_sun_time())
	time_row.add_child(_sun_time)
	var set_button := Button.new()
	set_button.text = tr("Set")
	set_button.tooltip_text = tr("Sets the project's sun time; the presentation look then shows the sun at that time")
	set_button.pressed.connect(choose_sun_time)
	time_row.add_child(set_button)
	grid.add_child(time_row)

	_sun_status = Label.new()
	_sun_status.theme_type_variation = &"HintLabel"
	_sun_status.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_sun_status.custom_minimum_size = Vector2(430, 0)
	_sun_status.text = tr("The sun is set from the project's place at the time given here, in UTC. Leave it empty for the default: midsummer at 14:00 local standard time, without summer time.")
	grid.add_child(Control.new())
	grid.add_child(_sun_status)


## Sends the Sun row's time to the shell (T-234). An empty time is not sent: the project keeps its time.
func choose_sun_time() -> void:
	var text := _sun_time.text.strip_edges()
	if not text.is_empty():
		sun_time_chosen.emit(text)


## Shows the sun's answer (T-234): the time in local time, the elevation and the grid azimuth, through Fmt. Emits nothing.
func show_sun(answer: Dictionary) -> void:
	_sun_time.text = String(answer.get("utc", ""))
	_sun_status.text = tr("Sun at %s: elevation %s°, grid azimuth %s°") % [
		Fmt.local_time(String(answer.get("utc", ""))),
		Fmt.number(float(answer.get("elevation_deg", 0.0)), 1),
		Fmt.number(float(answer.get("grid_azimuth_deg", 0.0)), 1),
	]


## Shows a refused sun time or sun (T-234): the message as the backend gave it. Emits nothing.
func show_sun_refusal(message: String) -> void:
	_sun_status.text = message


## Shows the render choices without emitting anything (T-144 A).
func show_render(samples: int, taa: bool) -> void:
	for index in _msaa.item_count:
		if _msaa.get_item_metadata(index) == samples:
			_msaa.select(index)
	_taa.set_pressed_no_signal(taa)


## Shows the Diagnostics limits of every mode without emitting anything (T-144 C). `limits` is mode -> {cant_mm, min_radius_m,
## gradient_permille}, as [method UserSettings.diagnostics_limits_by_mode] gives it. The row of `in_use`, the drawn alignment's mode, is
## marked bold, with "(in use)".
func show_diagnostics_limits(limits: Dictionary, in_use := "") -> void:
	for mode: String in UserSettings.DIAGNOSTIC_MODES:
		var block: Dictionary = limits.get(mode, {})
		for key: String in UserSettings.DIAGNOSTIC_LIMIT_KEYS:
			(_limit_fields["%s/%s" % [mode, key]] as NumberField).set_value(float(block.get(key, 0.0)))
		var name_label := _mode_labels[mode] as Label
		var marked := mode == in_use
		var mode_name: String = diagnostic_mode_names()[mode]
		name_label.text = tr("%s (in use)") % mode_name if marked else mode_name
		if marked:
			name_label.add_theme_font_override(&"font", _bold_font)
		else:
			name_label.remove_theme_font_override(&"font")


## Shows the Overpass server address without emitting anything (T-154 C). An empty `endpoint` shows the default.
func show_overpass(endpoint: String) -> void:
	_overpass_field.text = endpoint
	_overpass_refusal.text = ""
	_overpass_refusal.visible = false


## Shows the paths of Blender and FFmpeg without emitting anything (T-236 B). An empty path shows the field's hint: the backend looks for
## the program itself.
func show_programs(blender: String, ffmpeg: String) -> void:
	(_program_fields[PROGRAM_BLENDER] as LineEdit).text = blender
	(_program_fields[PROGRAM_FFMPEG] as LineEdit).text = ffmpeg
	_program_refusal.text = ""
	_program_refusal.visible = false


## Keeps the program paths in `settings` (T-236 B): the dialog shows them each time it opens, and a path the user keeps is set and
## saved at once. The Output mode binds the shell's settings here, so the shell's own wiring stays as it is.
func bind_programs(settings: UserSettings) -> void:
	_program_settings = settings
	if not about_to_popup.is_connected(_on_programs_popup):
		about_to_popup.connect(_on_programs_popup)
	if not program_path_changed.is_connected(_keep_program):
		program_path_changed.connect(_keep_program)
	_on_programs_popup()


## The path field of `program` ([constant PROGRAM_BLENDER] or [constant PROGRAM_FFMPEG]), for the dialog's tests.
func program_field(program: String) -> LineEdit:
	return _program_fields.get(program) as LineEdit


## The Label that says why a typed program path is not kept (T-236 B), for the dialog's tests.
func program_refusal_label() -> Label:
	return _program_refusal


## Scrolls the Blender path into view of the body (T-236 B): the Output mode's Settings… button opens the dialog there.
func show_programs_row() -> void:
	reveal(_program_fields[PROGRAM_BLENDER])


## Shows and keeps the project's date for the rules through `checks` (T-289).
func bind_rules_date(checks: ChecksSession) -> void:
	_rules_date.bind(checks)
	about_to_popup.connect(_rules_date.refresh)


## Shows and keeps the choices of VR and the drawing distances in `settings` (T-313, T-340).
func bind_vr(settings: UserSettings) -> void:
	_vr.bind(settings)
	about_to_popup.connect(_vr.refresh)
	_distance.bind(settings)
	about_to_popup.connect(_distance.refresh)


## How far each mode draws (T-340).
func distance_box() -> DrawDistanceBox:
	return _distance


func vr_row() -> VrSettingsRow:
	return _vr


## The named folders of this computer (T-312), which linked files are found by.
func bind_references(store: ReferenceStore) -> void:
	_roots.bind(store)
	about_to_popup.connect(_roots.refresh)


func roots_box() -> ReferenceRootsBox:
	return _roots


## Scrolls the settings to the named folders ("Named folders…" of the References window).
func show_roots() -> void:
	reveal(_roots.add_button())
	_roots.new_name_field().grab_focus()


func rules_date_row() -> RulesDateRow:
	return _rules_date


## The Overpass server address field (T-154 C), for the dialog's tests.
func overpass_field() -> LineEdit:
	return _overpass_field


## The Label that says why a typed Overpass address is not kept (T-154 C), for the dialog's tests.
func overpass_refusal_label() -> Label:
	return _overpass_refusal


## The name Label of a mode's row in the limits table (T-144 C), for the dialog's tests.
func mode_label(mode: String) -> Label:
	return _mode_labels.get(mode) as Label


## The Diagnostics limit field of one mode and key (T-144 C), for the dialog's tests.
func limit_field(mode: String, key: String) -> NumberField:
	return _limit_fields.get("%s/%s" % [mode, key]) as NumberField


## Scrolls the Diagnostics limit field of one mode and key into view of the body (T-144 C, T-154 C): the body scrolls on a short screen.
func show_limit(mode: String, key: String) -> void:
	reveal(limit_field(mode, key))


func msaa_choice() -> OptionButton:
	return _msaa


func taa_box() -> CheckBox:
	return _taa


func _build() -> void:
	var halves := HBoxContainer.new()
	halves.add_theme_constant_override(&"separation", 16)
	add_child(halves)
	_list.name = "Pages"
	_list.theme_type_variation = &"PageList"
	_list.custom_minimum_size.x = LIST_PX
	_list.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED
	_list.accessibility_name = title
	_list.item_selected.connect(func(index: int) -> void: show_page(PAGES[index]))
	halves.add_child(_list)
	# The body scrolls, so the window keeps its size on a short screen (1280 by 680) and its Close button stays on screen (T-154 C).
	_body = ScrollContainer.new()
	_body.name = "SettingsBody"
	_body.custom_minimum_size = PAGE_SIZE
	_body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_body.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	halves.add_child(_body)
	var margin := MarginContainer.new()
	margin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	margin.add_theme_constant_override(&"margin_right", 12)
	_body.add_child(margin)
	var names := page_names()
	for page in PAGES:
		_list.add_item(names[page])
		var column := VBoxContainer.new()
		column.name = "Page_" + String(page)
		column.add_theme_constant_override(&"separation", 10)
		margin.add_child(column)
		_pages[page] = column
		var heading := Label.new()
		heading.text = names[page]
		heading.theme_type_variation = &"PageTitle"
		column.add_child(heading)

	_pages[PAGE_LOOK].add_child(_look_rows)
	_pages[PAGE_LOOK].add_child(LookSample.new())
	_build_rendering(_grid(PAGE_VIEW))
	_pages[PAGE_VIEW].add_child(_distance)
	_build_sun(_grid(PAGE_SUN))
	_vr = VrSettingsRow.new()
	_pages[PAGE_VR].add_child(_vr)
	_build_diagnostics(_pages[PAGE_LIMITS])
	_rules_date = RulesDateRow.new()
	_pages[PAGE_LIMITS].add_child(_rules_date)
	_pages[PAGE_FOLDERS].add_child(_roots)
	_build_overpass(_pages[PAGE_MAPS])
	_build_programs(_grid(PAGE_PROGRAMS))
	_build_foot()


func _grid(page: StringName) -> GridContainer:
	var grid := GridContainer.new()
	grid.columns = 2
	grid.add_theme_constant_override(&"h_separation", 16)
	grid.add_theme_constant_override(&"v_separation", 8)
	_pages[page].add_child(grid)
	return grid


## Where the choices are kept, left of the Close button.
func _build_foot() -> void:
	var foot := get_ok_button().get_parent() as HBoxContainer
	for spare in foot.get_children():
		if spare != get_ok_button():
			(spare as Control).size_flags_horizontal = Control.SIZE_FILL
	_kept.name = "Kept"
	_kept.theme_type_variation = &"HintLabel"
	_kept.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	foot.add_child(_kept)
	foot.move_child(_kept, 0)


## The OpenStreetMap server block (T-154 C): a heading, the address with a Reset button, one line saying the public server is shared,
## and the reason a typed address is refused. An address is kept on Enter or when its field loses focus.
func _build_overpass(column: VBoxContainer) -> void:
	var heading := Label.new()
	heading.text = tr("OpenStreetMap server (Overpass)")
	heading.theme_type_variation = &"PanelTitle"
	column.add_child(heading)
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 8)
	column.add_child(row)
	_overpass_field = LineEdit.new()
	_overpass_field.name = "OverpassServer"
	_overpass_field.placeholder_text = UserSettings.OVERPASS_DEFAULT_ENDPOINT
	_overpass_field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	# Enter keeps the field focused, so a refused address can be retyped and submitted again (T-154 C fix 2).
	_overpass_field.keep_editing_on_text_submit = true
	_overpass_field.text_submitted.connect(func(_typed: String) -> void: _commit_overpass(_overpass_field.text))
	_overpass_field.focus_exited.connect(func() -> void: _commit_overpass(_overpass_field.text))
	row.add_child(_overpass_field)
	var reset := Button.new()
	reset.name = "OverpassReset"
	reset.text = tr("Reset")
	reset.pressed.connect(func() -> void: _reset_overpass())
	row.add_child(reset)
	_overpass_refusal = Label.new()
	_overpass_refusal.name = "OverpassRefusal"
	_overpass_refusal.theme_type_variation = &"ErrorLabel"
	_overpass_refusal.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_overpass_refusal.custom_minimum_size = Vector2(430, 0)
	_overpass_refusal.visible = false
	column.add_child(_overpass_refusal)
	var gentle := Label.new()
	gentle.theme_type_variation = &"HintLabel"
	gentle.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	gentle.custom_minimum_size = Vector2(430, 0)
	gentle.text = tr("The public server is shared by everyone: use it gently, and keep to a few imports at a time.")
	column.add_child(gentle)
	var kept := Label.new()
	kept.name = "OverpassKept"
	kept.theme_type_variation = &"HintLabel"
	kept.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	kept.custom_minimum_size = Vector2(430, 0)
	kept.text = tr("Kept in this computer's settings, never in a project. A key in the address is stored as typed.")
	column.add_child(kept)


## Keeps a typed Overpass address when it is usable, and says why when it is not (the last usable address stays). An empty field is
## the default server.
func _commit_overpass(typed: String) -> void:
	var url := typed.strip_edges()
	if url.is_empty():
		url = UserSettings.OVERPASS_DEFAULT_ENDPOINT
	var reason := UserSettings.overpass_refusal(url)
	_overpass_refusal.text = reason
	_overpass_refusal.visible = not reason.is_empty()
	if not reason.is_empty():
		_body.ensure_control_visible.call_deferred(_overpass_refusal)
	else:
		overpass_endpoint_changed.emit(url)


## Restores the default Overpass server and keeps it (the Reset button).
func _reset_overpass() -> void:
	_overpass_field.text = UserSettings.OVERPASS_DEFAULT_ENDPOINT
	_commit_overpass(_overpass_field.text)


## The first rows of the page 3D view (T-144 A): anti-aliasing and temporal anti-aliasing, both for the 3D view only. Its rows take focus like the others, as a dialog is outside the
## shell's focus guard.
func _build_rendering(grid: GridContainer) -> void:
	var msaa_label := Label.new()
	msaa_label.text = tr("Anti-aliasing")
	grid.add_child(msaa_label)
	_msaa = OptionButton.new()
	_msaa.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	for samples in UserSettings.MSAA_CHOICES:
		_msaa.add_item(_msaa_name(samples))
		_msaa.set_item_metadata(_msaa.item_count - 1, samples)
	_msaa.item_selected.connect(_on_msaa_selected)
	grid.add_child(_msaa)

	var msaa_note := Label.new()
	msaa_note.theme_type_variation = &"HintLabel"
	msaa_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	msaa_note.custom_minimum_size = Vector2(430, 0)
	msaa_note.text = (
		tr("Smooths jagged edges in the 3D view, such as far-away track. The panels and the ribbon are not affected.")
		+ " "
		+ tr("Higher settings use more video memory.")
	)
	grid.add_child(Control.new())
	grid.add_child(msaa_note)

	var taa_label := Label.new()
	taa_label.text = tr("Temporal anti-aliasing")
	grid.add_child(taa_label)
	_taa = CheckBox.new()
	_taa.toggled.connect(_on_taa_toggled)
	grid.add_child(_taa)

	var taa_note := Label.new()
	taa_note.theme_type_variation = &"HintLabel"
	taa_note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	taa_note.custom_minimum_size = Vector2(430, 0)
	taa_note.text = tr("Smooths shimmering edges further. It can blur motion.")
	grid.add_child(Control.new())
	grid.add_child(taa_note)


## The programs of offline rendering (T-236 B): Blender's and FFmpeg's program files, each with a Choose…
## button. A path is kept on Enter, when its field loses focus, or when a file is chosen; an empty field lets the backend look for the
## program itself.
func _build_programs(grid: GridContainer) -> void:
	var rows := {
		PROGRAM_BLENDER: [tr("Blender"), tr("Look for Blender in the usual places")],
		PROGRAM_FFMPEG: [tr("FFmpeg"), tr("Look for FFmpeg on the PATH")],
	}
	for program: String in [PROGRAM_BLENDER, PROGRAM_FFMPEG]:
		var label := Label.new()
		label.text = String(rows[program][0])
		grid.add_child(label)
		var row := HBoxContainer.new()
		row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_theme_constant_override(&"separation", 8)
		var field := LineEdit.new()
		field.name = "%sPath" % program.capitalize()
		field.placeholder_text = String(rows[program][1])
		field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		field.keep_editing_on_text_submit = true
		field.text_submitted.connect(func(_typed: String) -> void: _commit_program(program, field.text))
		field.focus_exited.connect(func() -> void: _commit_program(program, field.text))
		row.add_child(field)
		var choose := Button.new()
		choose.name = "%sChoose" % program.capitalize()
		choose.text = tr("Choose…")
		choose.tooltip_text = tr("Choose the program's file.")
		choose.pressed.connect(func() -> void: _pick_program(program))
		row.add_child(choose)
		grid.add_child(row)
		_program_fields[program] = field
	_program_refusal = Label.new()
	_program_refusal.name = "ProgramRefusal"
	_program_refusal.theme_type_variation = &"ErrorLabel"
	_program_refusal.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_program_refusal.custom_minimum_size = Vector2(430, 0)
	_program_refusal.visible = false
	var note := Label.new()
	note.theme_type_variation = &"HintLabel"
	note.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	note.custom_minimum_size = Vector2(430, 0)
	note.text = tr("Offline rendering uses Blender 4.2 or newer, and encoding to MP4 uses Blender or FFmpeg. Only a program whose file is named blender or ffmpeg is run. Leave a field empty to let COYPU Builder look for the program.")
	# The refusal shares the note's cell: a hidden control is no cell of a grid, and the rows below would move by one (T-301).
	var messages := VBoxContainer.new()
	messages.add_child(_program_refusal)
	messages.add_child(note)
	grid.add_child(Control.new())
	grid.add_child(messages)


## Keeps a typed program path when it is absolute or empty, and says why when it is not (the last path stays).
func _commit_program(program: String, typed: String) -> void:
	var path := typed.strip_edges()
	var refused := not path.is_empty() and not path.is_absolute_path()
	_program_refusal.text = tr("A program's path must be a full path, such as the one Choose… gives.") if refused else ""
	_program_refusal.visible = refused
	if refused:
		_body.ensure_control_visible.call_deferred(_program_refusal)
		return
	program_path_changed.emit(program, path)


func _pick_program(program: String) -> void:
	if _program_dialog == null:
		_program_dialog = FileDialog.new()
		_program_dialog.name = "ProgramDialog"
		_program_dialog.access = FileDialog.ACCESS_FILESYSTEM
		_program_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
		_program_dialog.file_selected.connect(_on_program_file)
		add_child(_program_dialog)
	_program_picking = program
	var blender := program == PROGRAM_BLENDER
	_program_dialog.title = tr("Blender's program file") if blender else tr("FFmpeg's program file")
	var current := (_program_fields[program] as LineEdit).text.strip_edges()
	if current.is_absolute_path():
		_program_dialog.current_dir = current.get_base_dir()
	_program_dialog.popup_centered_ratio(0.6)


func _on_program_file(path: String) -> void:
	(_program_fields[_program_picking] as LineEdit).text = path
	_commit_program(_program_picking, path)


func _on_programs_popup() -> void:
	if _program_settings != null:
		show_programs(_program_settings.blender_path(), _program_settings.ffmpeg_path())


func _keep_program(program: String, path: String) -> void:
	if _program_settings == null:
		return
	if program == PROGRAM_BLENDER:
		_program_settings.set_blender_path(path)
	else:
		_program_settings.set_ffmpeg_path(path)
	_program_settings.save()


## The Diagnostics limits (T-144 C), one block per alignment mode in the same grid: a mode heading, then the three limits. A value of 0
## means no limit. The fields take focus like the other rows, as the dialog is outside the shell's focus guard.
func _build_diagnostics(column: VBoxContainer) -> void:
	var about := Label.new()
	about.theme_type_variation = &"HintLabel"
	about.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	about.custom_minimum_size = Vector2(430, 0)
	about.text = (
		tr("The limits Diagnostics colours against, for the mode of the drawn alignment. 0 sets no limit.")
		+ " "
		+ tr("A value is kept on Enter or when its field loses focus.")
	)
	column.add_child(about)
	_bold_font = FontVariation.new()
	_bold_font.base_font = ThemeDB.fallback_font
	_bold_font.variation_embolden = 0.6
	var table := GridContainer.new()
	table.columns = 1 + UserSettings.DIAGNOSTIC_LIMIT_KEYS.size()
	table.add_theme_constant_override(&"h_separation", 12)
	table.add_theme_constant_override(&"v_separation", 4)
	column.add_child(table)
	table.add_child(_table_head(tr("Mode")))
	for key: String in UserSettings.DIAGNOSTIC_LIMIT_KEYS:
		table.add_child(_table_head(diagnostic_column_labels()[key]))
	for mode: String in UserSettings.DIAGNOSTIC_MODES:
		var name_label := Label.new()
		name_label.text = diagnostic_mode_names()[mode]
		table.add_child(name_label)
		_mode_labels[mode] = name_label
		for key: String in UserSettings.DIAGNOSTIC_LIMIT_KEYS:
			var field := NumberField.new()
			field.minimum = 0.0
			field.arrow_step = DIAGNOSTIC_KEY_STEPS[key]
			field.custom_minimum_size = Vector2(120, 0)
			field.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			field.text_submitted.connect(func(_typed: String) -> void: _commit_limit(mode, key, field))
			field.focus_exited.connect(func() -> void: _commit_limit(mode, key, field))
			table.add_child(field)
			_limit_fields["%s/%s" % [mode, key]] = field


## A limit is kept when its field is confirmed (T-144 C review item 2): a value that is not valid is not kept, and the last valid one stays.
func _commit_limit(mode: String, key: String, field: NumberField) -> void:
	if field.is_valid():
		diagnostics_limit_changed.emit(mode, key, field.value())


func _table_head(text: String) -> Label:
	var head := Label.new()
	head.text = text
	head.theme_type_variation = &"HintLabel"
	return head


## The name of each diagnostic mode, as the settings table shows it.
static func diagnostic_mode_names() -> Dictionary:
	return {
		"heavy_rail": TranslationServer.translate("Heavy rail"),
		"light_rail_tram": TranslationServer.translate("Tram"),
		"trolleybus": TranslationServer.translate("Trolleybus"),
		"road_service": TranslationServer.translate("Service road"),
	}


## The heading of each diagnostic limit column.
static func diagnostic_column_labels() -> Dictionary:
	return {
		"cant_mm": TranslationServer.translate("Max cant [mm]"),
		"min_radius_m": TranslationServer.translate("Min radius [m]"),
		"gradient_permille": TranslationServer.translate("Max gradient [‰]"),
	}


static func _msaa_name(samples: int) -> String:
	if samples == 0:
		return TranslationServer.translate("Off")
	return TranslationServer.translate("MSAA %s×") % Fmt.count(samples)


func _on_msaa_selected(index: int) -> void:
	msaa_selected.emit(_msaa.get_item_metadata(index))


func _on_taa_toggled(on: bool) -> void:
	taa_toggled.emit(on)
