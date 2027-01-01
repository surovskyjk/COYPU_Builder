class_name ProjectFiles
extends RefCounted
## The File group's behaviour (T-145 B): New, Open…, Save, Save As…, Open COYPU run… and the Recent list. [UiShell] owns
## one, routes the ribbon's commands and the shortcuts to it, and passes it the recent-file settings.
##
## Every command that replaces the open project runs in one order (T-145 Part B, decision 4): the unsaved-changes prompt
## (only when the project is dirty), the backend call, and on success [method Session.stage_project_switch], then a reload of
## the main scene. The reloaded scene mirrors the backend's project. On failure nothing is reloaded, unless the backend holds a
## different project than the client does (decision 3), and the backend's sentence goes to the status bar, and to a message
## dialog for a save or an open. A command in flight disables the File group ([signal busy_changed]), and a command that
## arrives meanwhile is dropped. A reload keeps the group disabled: the scene that holds this object is being replaced.
##
## Closing the window (decision 4) is asked through [method confirm_close]: while a save runs the close waits for it; during
## a New, an Open or an Open run it is allowed at once; during a prompt or a file picker it is refused.
##
## Save on a project that was never saved opens Save As first, and a cancelled Save As cancels the whole action. Save on a
## clean project still saves. Every path written to the recent list is one the user chose; a recent entry whose file has gone
## is removed when it is chosen, with "<path> no longer exists".
##
## The seams below are for the tests: nothing in the application sets them. Each replaces one call (the backend request,
## the file picker, the prompt, the reload) with a Callable of the same shape.

signal busy_changed(busy: bool)
## Emitted when a save ends, with whether it saved. A close request that arrives during a save waits for this.
signal save_settled(saved: bool)
## [method save_failure] changed.
signal save_failure_changed()

const DEFAULT_TIMEOUT_SEC := 30.0
## `project.new`, `project.save` and `project.open` are barriers and can queue behind an import of up to 600 s (decision 3).
const OPEN_TIMEOUT_SEC := 600.0
const IMPORT_TIMEOUT_SEC := 600.0
const SAVE_EXTENSION := ".coypub"
const OPENING_WIDTH_PX := 360
const OPENING_HEIGHT_PX := 96
## An open that takes longer than this shows its progress and a Cancel (T-163 Part B); a quick one shows neither.
const OPENING_PROGRESS_DELAY_SEC := 0.5
## The opening modal's height once its progress line and Cancel show.
const OPENING_PROGRESS_HEIGHT_PX := 150
const OPENING_CANCEL_ACTION := &"cancel_open"
## The width of the message dialog of a failure: a long sentence wraps inside it (review item 2).
const FAILURE_WIDTH_PX := 560
const FIT_FRAMES := 3
const FIT_START_HEIGHT_PX := 120  # the height a dialog pops up at, before its text is measured (no 1 px flash)
const ERROR_CODE_FALLBACK := "E_INTERNAL"
const DIRTY_MARK := "• "
## The plain sentences of the backend's local failures (decision 3): no method name and no count.
## The status line after a save, with the project's name in the place of %s.
static func saved_text() -> String:
	return TranslationServer.translate("Saved %s")


static func sentence_by_code() -> Dictionary:
	return {
		"E_TIMEOUT": TranslationServer.translate("The calculation service did not answer in time."),
		"E_BUSY": TranslationServer.translate("The calculation service is busy with other work; try again when it finishes."),
		"E_DISCONNECTED": TranslationServer.translate("The calculation service is not connected."),
	}

## The refusal of a save over a file that another program has put in the project file's place (T-342).
const FILE_REPLACED := "E_FILE_REPLACED"

## How long the end of a project may take before the app ends without it: the backend's store then keeps the work (T-326).
const CLOSE_TIMEOUT_SEC := 3.0
## [method close_project] kept nothing, since nothing was unsaved.
const NO_COPY := "none"
## The same for a new project without a file and without a change: nothing of it goes to the next start.
const NEW_PROJECT := "new"
## There was unsaved work, and [method close_project] got no copy of it: the backend could not make one now and keeps the work for the next
## start, or could not keep it at all. The words of `project.close`'s `unkept`.
const WORK_WAITS := "waiting"
const WORK_LOST := "lost"
## How long before this start the backend of the app that ended may have made its last copy.
const BEFORE_START_S := 15.0

const PICK_OPEN := &"open"
const PICK_SAVE := &"save"
const PICK_RUN := &"run"

## The plain start: `project.new` with no CRS and no template, and nothing after the reload (the capture driver's reopen).
const START_EMPTY := &"empty"

## Shortcut action names (project.godot) to the action the File group takes. Used by the shell, which decides whether a
## shortcut may fire at all (see [UiShell]).
const SHORTCUT_NEW := &"shell_new"
const SHORTCUT_OPEN := &"shell_open"
const STAYS_BEHIND_KEY := "reference.stays_behind"  # the save's warning about linked files left in the old folder (T-312)
const SHORTCUT_SAVE := &"shell_save"
const SHORTCUT_SAVE_AS := &"shell_save_as"
const SHORTCUT_ACTIONS: Array[StringName] = [SHORTCUT_NEW, SHORTCUT_OPEN, SHORTCUT_SAVE, SHORTCUT_SAVE_AS]

## The settings the recent list is kept in. Set by [UiShell] when it takes its settings; empty means no list.
var settings: UserSettings

## The project that `--read-only` opened at the start of this process (T-343), or "". Static, as a scene reload keeps the project.
static var _read_only_start := ""

## The COYPU run opened last and the id of the project it made (T-323): the tutorial knows the sample by it, after the reload too.
static var opened_run := {}

## The id of the project that a blank or a template start made last, or "" (T-323): new and empty as the next scene opens it.
static var made_new := ""

## The replaced content the user was last asked about, by its SHA-256 (T-342): one question for each. Static: a scene reload keeps it.
static var _noticed := ""
## Kept work is offered once per start of the app, and again after a backend that stopped by itself (T-326). Static: a scene reload is no start.
static var _offer_due := true
## The backend stopped with unsaved changes in the project: when it kept none of them, the user is told so.
static var _changes_at_risk := false

var _host: Node
## The backend holds unsaved work that it could not make a copy of yet (`recovery.list`'s `waiting`), or a copy that did not open.
var _work_waits := false
var _busy := false
var _reloading := false
var _follow_pending := false  # a joined switch that waited for the command in flight (F70)
var _prompting := false
var _picking := false
var _saving := false
var _save_failure := ""
var _failed_path := ""  # the file that save was for, "" for the project's own
var _failed_dirty := false
var _save_refused := false  # the save that settled last failed
## The user is leaving the project or works in another window, so a save that fails now says so in a window.
var _leaving := false
var _prompt: UnsavedChangesDialog
var _failure: AcceptDialog
var _replaced: ReplacedFileDialog
var _looking := false  # `project.file_state` is on its way
var _recovery: RecoveryOffer
var _odbl: AcceptDialog
var _open_dialog: FileDialog
var _save_dialog: FileDialog
var _run_dialog: FileDialog
var _recent_menu: PopupMenu
var _recent_paths := PackedStringArray()
var _recent_folder := ""  # a test's, else [method RecentProjectsFile.folder]
var _opening: AcceptDialog
var _opening_rect := Rect2i()
var _opening_wanted := false
var _opening_stem := ""
var _opening_cancel: Button
## The `job_id` of the `project.open` in flight (T-163 Part B), "" when none is.
var _open_job := ""
## The open's progress and Cancel are shown (after [member progress_delay_sec]).
var _open_progress_shown := false
## The open's latest progress sentence, "" before the first `job.progress`.
var _open_progress := ""
## Cancel was pressed: `job.cancel` is sent and the modal says "Stopping…" until the open ends.
var _open_stopping := false

## How long an open runs before its progress and Cancel show. A test seam; the application keeps the default.
var progress_delay_sec := OPENING_PROGRESS_DELAY_SEC

var _new_dialog: NewProjectDialog
var _alignment_dialog: ConfirmationDialog
var _alignment_choice: OptionButton
var _last_derivation: Dictionary = {}

var _start_override := Callable()
var _alignment_override := Callable()
var _request_override := Callable()
var _pick_override := Callable()
var _prompt_override := Callable()
var _reload_override := Callable()
var _replaced_override := Callable()
var _offer_override := Callable()


## The window title for a project: "<name> — COYPU Builder", with "• " before the name when the project is dirty and "(read-only)" after it
## when its changes are refused.
static func window_title(project_name: String, dirty: bool, read_only := false) -> String:
	var shown := TranslationServer.translate("%s (read-only)") % project_name if read_only else project_name
	return "%s%s%s" % [DIRTY_MARK if dirty else "", shown, TranslationServer.translate(" — COYPU Builder")]


## Whether the open project is still the one that `--read-only` opened: a restart of the app then opens it for reading again (T-343).
static func is_read_only_start() -> bool:
	var state := Session.project_state()
	return not _read_only_start.is_empty() and bool(state.get("read_only", false)) and state.get("path") == _read_only_start


## The File-group action of a shortcut key press, or &"" for any other key. Only the four File shortcuts match, and each
## matches its exact modifiers, so Ctrl+S does not also fire Save As.
static func action_for_key(event: InputEventKey) -> StringName:
	if event == null or not event.pressed or event.echo:
		return &""
	for action: StringName in SHORTCUT_ACTIONS:
		if event.is_action_pressed(action, false, true):
			return action
	return &""


## The labels of the Recent menu (T-145 B): each path's file name, and where two entries share a file name, its parent
## folder too, in parentheses. Backslashes count as separators.
static func recent_labels(paths: PackedStringArray) -> PackedStringArray:
	var counts := {}
	for path in paths:
		var name := _file_name(path)
		counts[name] = int(counts.get(name, 0)) + 1
	var labels := PackedStringArray()
	for path in paths:
		var name := _file_name(path)
		var folder := _folder_name(path)
		if int(counts[name]) > 1 and not folder.is_empty():
			labels.append(TranslationServer.translate("%s (%s)") % [name, folder])
		else:
			labels.append(name)
	return labels


static func _normalised(path: String) -> String:
	return path.replace("\\", "/")


static func _file_name(path: String) -> String:
	return _normalised(path).get_file()


static func _folder_name(path: String) -> String:
	return _normalised(path).get_base_dir().get_file()


## Builds the dialogs as children of `host`, which must be in the tree (the shell does this in its own `_ready`).
func setup(host: Node) -> void:
	_host = host
	EventBus.project_state_changed.connect(_on_state_changed)
	_prompt = UnsavedChangesDialog.new()
	host.add_child(_prompt)
	_replaced = ReplacedFileDialog.new()
	_replaced.dialog_autowrap = true
	_replaced.wrap_controls = false
	_replaced.min_size = Vector2i(FAILURE_WIDTH_PX, 0)
	host.add_child(_replaced)
	_recovery = RecoveryOffer.new()
	host.add_child(_recovery)
	_failure = AcceptDialog.new()
	_failure.name = "FileFailure"
	_failure.title = tr("COYPU Builder")
	_failure.dialog_autowrap = true
	# The window keeps the size popup_centered gives it; by default it shrinks to its content, which wraps to nothing (review item 2).
	_failure.wrap_controls = false
	_failure.min_size = Vector2i(FAILURE_WIDTH_PX, 0)
	host.add_child(_failure)
	_odbl = AcceptDialog.new()
	_odbl.name = "OpenStreetMapNotice"
	_odbl.title = tr("OpenStreetMap data")
	_odbl.dialog_autowrap = true
	_odbl.wrap_controls = false
	_odbl.min_size = Vector2i(FAILURE_WIDTH_PX, 0)
	host.add_child(_odbl)
	_open_dialog = _file_dialog(FileDialog.FILE_MODE_OPEN_FILE, tr("Open a COYPU Builder project"), "*.coypub", tr("COYPU Builder project"))
	_save_dialog = _file_dialog(FileDialog.FILE_MODE_SAVE_FILE, tr("Save the project as"), "*.coypub", tr("COYPU Builder project"))
	_run_dialog = _file_dialog(FileDialog.FILE_MODE_OPEN_FILE, tr("Open a COYPU run"), "*.coypu", tr("COYPU run"))
	_recent_menu = PopupMenu.new()
	_recent_menu.name = "RecentFiles"
	host.add_child(_recent_menu)
	_recent_menu.id_pressed.connect(_on_recent_chosen)
	Backend.job_progress.connect(_on_job_progress)
	_new_dialog = NewProjectDialog.new()
	_new_dialog.requester = func(method: String, params: Dictionary) -> IpcEnvelope:
		return await _call(method, params)
	host.add_child(_new_dialog)
	_alignment_dialog = ConfirmationDialog.new()
	_alignment_dialog.name = "AlignmentChoice"
	_alignment_dialog.title = tr("Derive a design")
	_alignment_dialog.ok_button_text = tr("Derive")
	_alignment_dialog.dialog_text = tr("The file holds several alignments. Which one becomes the design?")
	_alignment_choice = OptionButton.new()
	_alignment_dialog.add_child(_alignment_choice)
	host.add_child(_alignment_dialog)


## The New project dialog (T-176), for the capture driver and the tests.
func new_project_dialog() -> NewProjectDialog:
	return _new_dialog


## The `design.derive` reply of the last COYPU or LandXML start (its report), for the tests; empty before one.
func last_derivation() -> Dictionary:
	return _last_derivation


func is_busy() -> bool:
	return _busy


## Whether the scene that owns this object is being replaced: what is kept for the next scene is not this one's to take.
func is_reloading() -> bool:
	return _reloading


## The unsaved-changes prompt, for the capture driver and the tests.
func prompt() -> UnsavedChangesDialog:
	return _prompt


## The question about a file that another program replaced (T-342), for the capture driver and the tests.
func replaced_dialog() -> ReplacedFileDialog:
	return _replaced


## Why the last save failed, in a sentence, or "" since the project was saved (T-354).
func save_failure() -> String:
	return _save_failure


## Coroutine. Tries the save that failed once more, to the same file.
func retry_save() -> void:
	if _save_failure.is_empty() or not _begin():
		return
	if _failed_path.is_empty():
		await _save_current()
	else:
		await _save_to(_failed_path)
	_end()


## Takes the failure away unsaved: for a project without changes, which loses nothing.
func forget_save_failure() -> void:
	_set_save_failure("")


## Somebody else saved the project, such as an assistant: the failure is solved.
func _on_state_changed() -> void:
	if _failed_dirty and not _saving and not _save_failure.is_empty() and not bool(Session.project_state().get("dirty", false)):
		_set_save_failure("")


func _set_save_failure(sentence: String) -> void:
	if sentence != _save_failure:
		_save_failure = sentence
		save_failure_changed.emit()


## The message dialog of a failed open or run, and of a failed save while leaving the project (decision 3), for the tests.
func failure_dialog() -> AcceptDialog:
	return _failure


## The message dialog that gives the ODbL note of a project with OpenStreetMap data (T-154 C), for the tests.
func odbl_dialog() -> AcceptDialog:
	return _odbl


## The modal "Opening <name>…" while it is shown, else null (decision 2).
func opening_window() -> AcceptDialog:
	return _opening if _opening != null and is_instance_valid(_opening) and _opening.visible else null


## The Cancel of the opening modal (T-163 Part B), shown once the open has run for [member progress_delay_sec]; null before the first
## open.
func opening_cancel_button() -> Button:
	return _opening_cancel


## The Recent menu, for the capture driver and the tests.
func recent_menu() -> PopupMenu:
	return _recent_menu


## The file picker of one kind, for the tests.
func picker(kind: StringName) -> FileDialog:
	return _dialog_for(kind)


## The windows this object holds that can be open, so the capture driver can mask them as chrome.
func windows() -> Array[Window]:
	var found: Array[Window] = [_prompt, _replaced, _failure, _odbl, _new_dialog, _alignment_dialog]
	if opening_window() != null:
		found.append(_opening)
	return found


## Shows the unsaved-changes prompt for the open project without waiting (a capture pose).
func show_prompt_preview() -> void:
	_prompt.show_prompt(_project_name())


func dismiss_prompt() -> void:
	_prompt.dismiss()
	_replaced.dismiss()


## Shows the question about a replaced file without waiting (a capture pose): after a refused save, or before one.
func show_replaced_preview(saving: bool) -> void:
	var file := _project_name() + SAVE_EXTENSION
	_show_fitted(_replaced, _replaced.pose_save(file) if saving else _replaced.pose_notice(file, true))


## Shows the notice of a failed save without a save (a capture pose); "" takes it away.
func show_save_failure_preview(sentence: String) -> void:
	_set_save_failure(sentence)


func close_recent_menu() -> void:
	_recent_menu.hide()


func dismiss_failure() -> void:
	_failure.hide()


## Shows the modal "Opening <name>…" without a call behind it (a capture pose). [method dismiss_opening] takes it away.
func show_opening_preview(stem: String) -> void:
	_show_opening(stem)


func dismiss_opening() -> void:
	_hide_opening()


## Shows a failure's whole sentence: in the status bar, and in the message dialog (decision 3).
func show_failure(text: String) -> void:
	EventBus.status_message.emit(text)
	await _show_fitted(_failure, text)


## Shows the ODbL note of a project with OpenStreetMap data in its message dialog (T-154 C). The caller asks
## `Session.odbl_note_due` first, so the note comes once per session; the status line never carries it.
func show_odbl_notice(text: String) -> void:
	await _show_fitted(_odbl, text)


## Opens `dialog` at the fixed width and [constant FIT_START_HEIGHT_PX], then fits its height to its text: the
## content's minimum size is only known after [constant FIT_FRAMES] frames (T-154 C fix 2, blocker 1). A popup
## opened at zero height flashed as a 1 px window (T-154 C fix 3, N5). The host may leave the tree during the
## wait, so each wait is followed by a check, and the fit stops quietly once the host or the dialog is gone.
func _show_fitted(dialog: AcceptDialog, text: String) -> void:
	dialog.dialog_text = text
	# Clamped, so a window smaller than the dialog (the headless test window) gives a non-negative position.
	dialog.popup_centered_clamped(Vector2i(FAILURE_WIDTH_PX, FIT_START_HEIGHT_PX))
	for _frame in FIT_FRAMES:
		await _host.get_tree().process_frame
		if not is_instance_valid(_host) or not _host.is_inside_tree():
			return
	if not is_instance_valid(_host) or not is_instance_valid(dialog) or not dialog.visible:
		return
	dialog.size = Vector2i(FAILURE_WIDTH_PX, int(dialog.get_contents_minimum_size().y))
	dialog.move_to_center()


## Opens the Recent menu below `anchor`: up to eight entries, the file names (see [method recent_labels]), with the full path as
## each tooltip.
func open_recent_menu(anchor: Control) -> void:
	_recent_menu.clear()
	_recent_paths = settings.recent_files() if settings != null else PackedStringArray()
	if _recent_paths.is_empty():
		_recent_menu.add_item(tr("No recent files"), 0)
		_recent_menu.set_item_disabled(0, true)
	var labels := recent_labels(_recent_paths)
	for index in _recent_paths.size():
		_recent_menu.add_item(labels[index], index)
		_recent_menu.set_item_tooltip(index, _recent_paths[index])
	# An explicit rectangle: a plain popup() keeps the menu where it last was, not under the button (decision 10).
	var rect := anchor.get_global_rect()
	var at := Vector2i(int(rect.position.x), int(rect.end.y))
	_recent_menu.popup(Rect2i(at, Vector2i(_recent_menu.get_contents_minimum_size())))


## The folder a file dialog starts in (decision 10): Save As starts in the project's folder when there is one, Open and Open
## COYPU run in the folder of the top Recent entry. Otherwise both start in the user's Documents folder.
func start_folder(kind: StringName) -> String:
	var candidate := ""
	if kind == PICK_SAVE:
		var stored: Variant = Session.project_state().get("path")
		if stored != null and not String(stored).is_empty():
			candidate = _normalised(String(stored)).get_base_dir()
	elif settings != null and not settings.recent_files().is_empty():
		candidate = _normalised(settings.recent_files()[0]).get_base_dir()
	if not candidate.is_empty() and DirAccess.dir_exists_absolute(ProjectSettings.globalize_path(candidate)):
		return candidate
	return OS.get_system_dir(OS.SYSTEM_DIR_DOCUMENTS)


## Test seams (see the class comment).
func set_request_override(override: Callable) -> void:
	_request_override = override


func set_pick_override(override: Callable) -> void:
	_pick_override = override


func set_prompt_override(override: Callable) -> void:
	_prompt_override = override


func set_reload_override(override: Callable) -> void:
	_reload_override = override


## `func(saving: bool) -> StringName` (a coroutine allowed): a choice of [ReplacedFileDialog] in place of the dialog (T-342).
func set_replaced_override(override: Callable) -> void:
	_replaced_override = override


static func forget_notice() -> void:
	_noticed = ""


## `func() -> Dictionary` (a coroutine allowed): the New project dialog's answer, see [method NewProjectDialog.choice_of].
func set_start_override(override: Callable) -> void:
	_start_override = override


## `func(alignments: Array) -> String` (a coroutine allowed): the alignment a LandXML start derives, "" for none.
func set_alignment_override(override: Callable) -> void:
	_alignment_override = override


# --- commands ------------------------------------------------------------------------------------------------

## New: the prompt, the New project dialog with its four starts (T-176), then the start the user chose.
func new_project() -> void:
	if not _begin():
		return
	if await _confirm_discard():
		var choice := await _ask_start()
		if not choice.is_empty():
			await _start_project(choice)
	_end()


## New with a start already chosen, without the dialog: `{"start": START_EMPTY}` is the plain `project.new`, and the others are
## those of [method NewProjectDialog.choice_of]. The unsaved-changes prompt still comes first.
func start_project(choice: Dictionary) -> void:
	if not _begin():
		return
	if await _confirm_discard():
		await _start_project(choice)
	_end()


## Open…: the prompt, the file picker, then the open.
func open_project() -> void:
	if not _begin():
		return
	if await _confirm_discard():
		var path := await _pick(PICK_OPEN)
		if not path.is_empty():
			await _open_path(path, true)
	_end()


## One entry of the Recent menu. A file that has gone is removed from the list and reported, and nothing else happens.
func open_recent(path: String) -> void:
	if not FileAccess.file_exists(path):
		_forget(path)
		EventBus.status_message.emit(tr("%s no longer exists") % path)
		return
	open_file(path)


## Opens a `.coypub` at `path` with the prompt and no file picker: the path a recent entry or a test names.
func open_file(path: String) -> void:
	if not _begin():
		return
	if await _confirm_discard():
		await _open_path(path, true)
	_end()


## Open COYPU run…: the prompt, the file picker, then a new project with the run imported into it.
func open_coypu_run() -> void:
	if not _begin():
		return
	if await _confirm_discard():
		var path := await _pick(PICK_RUN)
		if not path.is_empty():
			await _open_run(path)
	_end()


## Opens the COYPU run at `path` as a new project, with the prompt and no file picker: the start page's sample (T-306).
func open_run_file(path: String) -> void:
	if not _begin():
		return
	if await _confirm_discard():
		await _open_run(path)
	_end()


## Save: a never-saved project opens Save As; any other project is saved to its file, clean or not. `from_window`: another window asked,
## which would hide the notice of a failure, so a window says it too.
func save_project(from_window := false) -> void:
	if not _begin():
		return
	_leaving = from_window
	await _save_current()
	_leaving = false
	_end()


func save_project_as() -> void:
	if not _begin():
		return
	await _save_as()
	_end()


## Saves to `path` without a picker or a prompt (the capture driver's round trip).
func save_to(path: String) -> bool:
	if not _begin():
		return false
	var saved := await _save_to(path)
	_end()
	return saved


## Asked when the window closes (decision 4). True when the app may quit now. During a save it waits for the save: a saved
## project quits, a failed save keeps the window. During a New, an Open or an Open run it is true at once, because the prompt
## was answered and the open changes nothing until it replaces the project. During a prompt or a file picker it is false.
## When idle it asks the prompt as a save would: clean is true, Cancel and a failed save are false.
func confirm_close() -> bool:
	if _prompting or _picking:
		return false
	if _saving:
		EventBus.status_message.emit(tr("Closing when the save finishes"))
		var saved: bool = await save_settled
		if not saved and _save_refused and not _save_failure.is_empty():
			show_failure(_save_failure)
		return saved
	if _busy:
		return true
	if not _begin():
		return false
	var allowed := await _confirm_discard()
	_end()
	return allowed


## Asks the backend whether another program replaced the project's file, and the user what to do about it (T-342). [UiShell] calls it when
## the window gets the focus back. A file command in flight or an open dialog comes first: the next focus asks again.
func look_at_file() -> void:
	var path := _own_path()
	if path.is_empty() or _busy or _looking:
		return
	var project_id := Session.project_id()
	_looking = true
	var seen := await _call("project.file_state", {})
	_looking = false
	if seen.type != "res" or not is_instance_valid(_host) or not _host.is_inside_tree():
		return
	var state := String(seen.result.get("state", ""))
	var found := String(seen.result.get("found", ""))
	if state == "same":
		_noticed = ""
	if state != "replaced" or found == _noticed or Session.project_id() != project_id or _own_path() != path or _dialog_open():
		return
	if not _begin():
		return
	_noticed = found
	var for_reading := is_read_only_start()
	var choice := await _ask_replaced(false, _file_name(path))
	if choice == ReplacedFileDialog.CHOICE_OPEN and await _confirm_discard():
		# A save in the unsaved-changes question may have overwritten the new file: then there is none to open.
		if _own_path() != path or _noticed == found:
			await _open_path(path, true, for_reading)
	_end()


## Whether a dialog or a menu of any feature is open in the window: a question over it would take its place.
func _dialog_open() -> bool:
	for window: Window in _host.get_window().get_embedded_subwindows():
		if window.visible and (window.exclusive or window is Popup):
			return true
	return false


func _ask_replaced(saving: bool, file_name: String) -> StringName:
	_prompting = true
	var choice: StringName
	if _replaced_override.is_valid():
		var replaced: Variant = await _replaced_override.call(saving)
		choice = StringName(replaced)
	else:
		var dirty := bool(Session.project_state().get("dirty", false))
		_show_fitted(_replaced, _replaced.pose_save(file_name) if saving else _replaced.pose_notice(file_name, dirty))
		choice = await _replaced.chosen
	_prompting = false
	return choice


## The end of the project once [method confirm_close] allowed it: the backend is stopped by force next, which would leave the project's
## lock behind (T-326). Unsaved changes here are those the user chose not to save; a change nobody was asked about is kept.
func leave_project() -> void:
	await close_project(not bool(Session.project_state().get("dirty", false)))


## The end of the project before the app ends (T-326): the backend lets its file go, and keeps unsaved changes when `keep` says so.
## Returns the id of the copy that was made, [constant NO_COPY] or [constant NEW_PROJECT] when there was nothing to keep, [constant WORK_WAITS]
## or [constant WORK_LOST] when unsaved work has no copy, or "" when the backend did not say in time.
func close_project(keep: bool, timeout_sec: float = CLOSE_TIMEOUT_SEC) -> String:
	var path: Variant = Session.project_state().get("path")
	var is_new := not Session.project_id().is_empty() and (path == null or String(path).is_empty())
	var closed := await _call("project.close", {"keep": keep}, timeout_sec)
	if closed.type != "res":
		return ""
	if bool(closed.result.get("kept", false)):
		return String(closed.result.get("recovery_id", ""))
	var unkept := String(closed.result.get("unkept", ""))
	if not unkept.is_empty():
		return unkept
	return NEW_PROJECT if is_new else NO_COPY


## Offers the newest work that an earlier start, or a backend that stopped by itself, left unsaved (T-326).
func offer_recovery() -> void:
	if not _offer_due or not _begin():
		return
	_offer_due = false
	var copies := await _kept_copies()
	if copies.is_empty():
		_end()
		if _changes_at_risk:
			show_failure(tr("The calculation service restarted, so the project was closed. The unsaved changes could not be kept now. They are offered at the next start.")
					if _work_waits else tr("The calculation service restarted, so the project was closed. Changes since the last save are lost."))
		_changes_at_risk = false
		return
	_changes_at_risk = false
	var copy: Dictionary = copies[0]
	_prompting = true
	var choice := StringName(_offer_override.call(copy)) if _offer_override.is_valid() else await _recovery.ask(copy)
	_prompting = false
	if choice == RecoveryOffer.OPEN and await _confirm_discard():
		await _open_kept(copy, true)
	elif choice == RecoveryOffer.DELETE:
		var deleted := await _call("recovery.delete", {"recovery_id": copy["recovery_id"]})
		var gone := deleted.type == "res"
		EventBus.status_message.emit(tr("The kept changes were deleted") if gone else _message(deleted))
	_end()


## Opens, without a question, the work that the end of the VR software left unsaved in the project at `path` ("" for one without a file).
## `left` is what [method close_project] said in the app that ended. When its backend did not answer, this start has made the copy, or that
## backend did at its very end: an older copy is somebody's *Later* and is not touched. Returns false when no work was left: the file itself
## then holds the project. Either way this start has nothing more to offer: a New or an Open after it would else be met by an older copy.
func open_left_work(path: String, left: String) -> bool:
	_offer_due = false
	if left == NO_COPY or left == NEW_PROJECT:
		return false
	var started := Time.get_unix_time_from_system() - Time.get_ticks_msec() / 1000.0
	for copy: Dictionary in await _kept_copies():
		var is_it := String(copy.get("recovery_id", "")) == left
		if left.is_empty() or left == WORK_WAITS or left == WORK_LOST:
			is_it = String(copy.get("path", "")) == path and float(copy.get("kept_at", 0.0)) >= started - BEFORE_START_S
		if is_it:
			var opened := await _open_kept(copy, false)
			_work_waits = _work_waits or not opened
			return opened
	return false


## Tells the user what became of the project after the VR software ended (T-326): `left` as in [method open_left_work], and `opened` what
## that returned. Work that is not in the project now is said in a dialog too, so that nobody takes the project for whole.
func tell_taken_over(left: String, opened: bool) -> void:
	var missing := not opened and (_work_waits or not (left.is_empty() or left == NO_COPY or left == NEW_PROJECT))
	var text := taken_over_text(left, opened, _work_waits, not Session.project_id().is_empty())
	if missing and not _failure.visible:  # a copy that did not open has said why already
		show_failure(text)
	else:
		EventBus.status_message.emit(text)


## The sentence of [method tell_taken_over]. `waits` says that unsaved work is still to be offered, `shown` that a project is open.
static func taken_over_text(left: String, opened: bool, waits: bool, shown: bool) -> String:
	if not opened:
		if left == WORK_LOST and not waits:
			return TranslationServer.translate("The VR software was closed, so Builder started again on the desktop. The unsaved changes could not be kept.")
		if waits or not (left.is_empty() or left == NO_COPY or left == NEW_PROJECT):
			return TranslationServer.translate("The VR software was closed, so Builder started again on the desktop. The unsaved changes could not be opened now. They are offered at the next start.")
		if left == NEW_PROJECT:
			return TranslationServer.translate("The VR software was closed, so Builder started again on the desktop. The new project had no changes yet, so it was not kept.")
		if not shown:
			return TranslationServer.translate("The VR software was closed, so Builder started again on the desktop.")
	return TranslationServer.translate("The VR software was closed, so Builder started again on the desktop. The project is as it was.")


## Whether a backend that stopped by itself held unsaved changes, and nobody has been asked about them yet.
static func has_changes_at_risk() -> bool:
	return _changes_at_risk


## The kept work, newest first (`recovery.list`). Empty when the backend cannot say.
func _kept_copies() -> Array:
	var listed := await _call("recovery.list", {}, OPEN_TIMEOUT_SEC)
	_work_waits = listed.type == "res" and int(listed.result.get("waiting", 0)) > 0
	return listed.result.get("copies", []) if listed.type == "res" else []


func _open_kept(copy: Dictionary, reload: bool) -> bool:
	_show_opening(String(copy.get("name", "")))
	var envelope := await _call("recovery.open", {"recovery_id": copy["recovery_id"]}, OPEN_TIMEOUT_SEC)
	_hide_opening()
	return await _opened(envelope, reload)


## Test seam: `(copy) -> StringName`, a choice of [RecoveryOffer] in place of the dialog.
func set_offer_override(override: Callable) -> void:
	_offer_override = override


## Test seam: whether kept work is still to be offered.
static func set_offer_due(due: bool) -> void:
	_offer_due = due
	_changes_at_risk = false


func recovery_offer() -> RecoveryOffer:
	return _recovery


## Opens the `.coypub` named on the command line, at start-up: no prompt (nothing is open yet), no reload (the scene is
## already the one that shows it). The caller answers for the scene.
## The notices of the open (the warnings, and a pending sentence) are shown here too, so the caller needs no call of its own.
## With `read_only` (`--read-only`, T-343) the project opens for reading.
func open_at_startup(path: String, read_only := false) -> bool:
	var opened := await _open_path(path, false, read_only)
	if opened and _host.has_method("show_switch_notices"):
		_host.call("show_switch_notices")
	return opened


## Whether a `project.get` answer means the backend came back without the project the client still holds (decision 7): an
## `E_NO_PROJECT` error while `project_id` names a project.
static func restart_detected(got: IpcEnvelope, project_id: String) -> bool:
	return got.type == "err" and String(got.error.get("code", "")) == "E_NO_PROJECT" and not project_id.is_empty()


## The backend came back without the project (decision 7): the client has no project, the scene reloads, and a sentence says so. Unsaved
## changes are offered by the reloaded scene ([method offer_recovery]), as the backend that stopped has left them in its store (T-326).
func backend_restarted() -> void:
	var dirty := bool(Session.project_state().get("dirty", false))
	Session.stage_project_switch({}, PackedStringArray())
	if dirty:
		_offer_due = true
		_changes_at_risk = true
	else:
		Session.set_pending_message(tr("The calculation service restarted, so the project was closed."))
	_reload()


## A joined connection replaced the backend's project (F70): the scene reloads to mirror it, as after an open, with the open's
## warnings. The project is read with `project.get` and staged with the same call as a failed open's (see [method _after_failure]).
## The status bar of the reloaded shell says what the assistant did ([method assistant_switch_note]). A command in flight is waited
## for: the switch is then made when it ends, so it never replaces a project that command is still opening.
func follow_switch() -> void:
	if not _begin():
		_follow_pending = true
		return
	var got := await _call("project.get", {})
	if got.type == "res":
		var warnings := Messages.warnings_of(got.result)
		Session.stage_project_switch(got.result, warnings)
		Session.set_pending_status(assistant_switch_note(got.result))
		_reload()
	else:
		await _after_failure(got, false, false)
	_end()


## The status note of a reload an assistant's switch made (F70): "An assistant created a new project." when the project has no file
## yet, else "An assistant opened <name>.".
static func assistant_switch_note(state: Dictionary) -> String:
	var path: Variant = state.get("path")
	if path == null or String(path).is_empty():
		return TranslationServer.translate("An assistant created a new project.")
	return TranslationServer.translate("An assistant opened %s.") % String(state.get("name", TranslationServer.translate("Untitled")))


# --- the starts of a new project (T-176) ---------------------------------------------------------------------

## The start the user chooses in the New project dialog, which lists the templates `template.list` gives; {} when cancelled.
func _ask_start() -> Dictionary:
	if _start_override.is_valid():
		var replaced: Variant = await _start_override.call()
		return replaced if replaced is Dictionary else {}
	var listed := await _call("template.list", {})
	_new_dialog.set_templates(listed.result.get("templates", []) if listed.type == "res" else [])
	_prompting = true
	var choice := await _new_dialog.ask()
	_prompting = false
	return choice


## Carries out a start: `project.new` (with the CRS or the template), then for a COYPU or LandXML start the import and the
## derivation, then the reload. The next scene's first step is left in [method Session.set_pending_start]; a refused derivation
## leaves its report as the pending sentence, and the import stays in the project.
func _start_project(choice: Dictionary) -> void:
	var start := StringName(choice.get("start", START_EMPTY))
	var params := {}
	if choice.has("crs") and start != NewProjectDialog.START_LANDXML:  # T-297: a LandXML file's own CRS comes first
		params["crs"] = String(choice["crs"])
	if start == NewProjectDialog.START_TEMPLATE:
		params["template"] = String(choice.get("template", ""))
	if choice.has("place"):
		var place: Array = choice["place"]
		params["base_point"] = {"easting": float(place[0]), "northing": float(place[1]), "height": 0.0}
	var importing := start in [NewProjectDialog.START_COYPU, NewProjectDialog.START_LANDXML, NewProjectDialog.START_IFC]
	var path := String(choice.get("path", ""))
	if importing:
		_show_opening(_stem(path))
	var created := await _call("project.new", params, OPEN_TIMEOUT_SEC)
	if created.type != "res":
		_hide_opening()
		await _after_failure(created, true, importing)
		return
	Session.stage_project_switch(created.result, PackedStringArray())
	match start:
		NewProjectDialog.START_BLANK, NewProjectDialog.START_TEMPLATE:
			made_new = String(created.result.get("project_id", ""))
			Session.set_pending_start({"kind": "draw"})
		NewProjectDialog.START_COYPU, NewProjectDialog.START_LANDXML, NewProjectDialog.START_IFC:
			var imported := await _call(import_method(start), {"path": path}, IMPORT_TIMEOUT_SEC)
			if start == NewProjectDialog.START_LANDXML and String(imported.error.get("code", "")) == "E_CRS_REQUIRED":
				imported = await _call(import_method(start), {"path": path, "crs": String(choice.get("crs", ""))}, IMPORT_TIMEOUT_SEC)
			_hide_opening()
			if imported.type != "res":
				Session.set_pending_message(_message(imported))
			else:
				Session.set_pending_status(import_warnings_text(imported.result))  # T-255
				await _derive_from(imported.result.get("alignments", []))
	_reload()


## The import a start with a file sends: `import.coypu`, `import.landxml`, or `import.ifc_alignments` (T-227).
static func import_method(start: StringName) -> String:
	match start:
		NewProjectDialog.START_COYPU:
			return "import.coypu"
		NewProjectDialog.START_IFC:
			return "import.ifc_alignments"
	return "import.landxml"


## Derives a design from one of the imported `alignments` (the user picks when there are several) and asks the next scene to
## edit it. A refusal leaves the report's sentences for the next scene.
func _derive_from(alignments: Array) -> void:
	if alignments.is_empty():
		return
	var alignment_id := String((alignments[0] as Dictionary).get("alignment_id", ""))
	if alignments.size() > 1:
		alignment_id = await _pick_alignment(alignments)
		if alignment_id.is_empty():
			return
	var derived := await _call("design.derive", {"alignment_id": alignment_id}, IMPORT_TIMEOUT_SEC)
	_last_derivation = derived.result if derived.type == "res" else {}
	if derived.type != "res":
		Session.set_pending_message(_message(derived))
		return
	if not bool(derived.result.get("stored", false)):
		Session.set_pending_message(derivation_refusal(derived.result.get("report", {})))
		return
	Session.set_pending_start({"kind": "edit", "design_id": String(derived.result.get("design_id", ""))})


## The sentence of a derivation the backend refused: its report's sentences, one per line, after a line that says the import
## stays.
static func derivation_refusal(report: Dictionary) -> String:
	var lines := PackedStringArray([TranslationServer.translate("The alignment was imported, but no design could be derived from it:")])
	for key in ["unrepresented", "element_report"]:
		for line in report.get(key, []):
			lines.append(String(line))
	return "\n".join(lines)


func _pick_alignment(alignments: Array) -> String:
	if _alignment_override.is_valid():
		var replaced: Variant = await _alignment_override.call(alignments)
		return String(replaced)
	_alignment_choice.clear()
	for entry: Dictionary in alignments:
		DataText.add_item(_alignment_choice, String(entry.get("name", entry.get("alignment_id", ""))))
	_alignment_choice.select(0)
	var state := {"done": false, "ok": false}
	var on_ok := func() -> void:
		state["ok"] = true
		state["done"] = true
	var on_cancel := func() -> void:
		state["done"] = true
	_alignment_dialog.confirmed.connect(on_ok)
	_alignment_dialog.canceled.connect(on_cancel)
	_hide_opening()
	_prompting = true
	_alignment_dialog.popup_centered(Vector2i(FAILURE_WIDTH_PX, 0))
	while not bool(state["done"]):
		await _host.get_tree().process_frame
	_prompting = false
	_alignment_dialog.confirmed.disconnect(on_ok)
	_alignment_dialog.canceled.disconnect(on_cancel)
	if not bool(state["ok"]):
		return ""
	return String((alignments[_alignment_choice.selected] as Dictionary).get("alignment_id", ""))


# --- the switch ----------------------------------------------------------------------------------------------

func _begin() -> bool:
	if _busy:
		return false
	_busy = true
	busy_changed.emit(true)
	return true


## `_reloading` keeps the group disabled, because the scene that owns this object is being replaced.
func _end() -> void:
	if _reloading:
		return
	_busy = false
	busy_changed.emit(false)
	if _follow_pending:
		_follow_pending = false
		follow_switch.call_deferred()


func _confirm_discard() -> bool:
	var state := Session.project_state()
	if not bool(state.get("dirty", false)):
		return true
	var choice: StringName = await _ask_prompt(_project_name())
	if choice == UnsavedChangesDialog.CHOICE_DISCARD:
		return true
	if choice == UnsavedChangesDialog.CHOICE_SAVE:
		_leaving = true
		var saved := await _save_current()
		_leaving = false
		return saved
	return false


func _ask_prompt(project_name: String) -> StringName:
	_prompting = true
	var answer: StringName
	if _prompt_override.is_valid():
		var replaced: Variant = await _prompt_override.call(project_name)
		answer = StringName(replaced)
	else:
		answer = await _prompt.ask(project_name)
	_prompting = false
	return answer


## `project.open` and the switch it makes. Returns whether the project opened. A reload follows an open that replaces the scene.
## The open is a job (T-163 Part B): after [member progress_delay_sec] the modal shows its progress and a Cancel. A cancelled open
## leaves the backend's project as it was, so nothing is reloaded and no failure is shown.
func _open_path(path: String, reload: bool, read_only := false) -> bool:
	_show_opening(_stem(path))
	var job_id := Backend.new_job_id()
	_open_job = job_id
	_host.get_tree().create_timer(progress_delay_sec).timeout.connect(_show_open_progress.bind(job_id))
	var params := {"path": path, "job_id": job_id}
	if read_only:
		params["read_only"] = true
	var envelope := await _call("project.open", params, OPEN_TIMEOUT_SEC)
	if envelope.type == "res":
		_read_only_start = String(envelope.result.get("path", path)) if read_only else ""
	_end_open_job()
	_hide_opening()
	if Backend.is_cancelled(envelope):
		EventBus.status_message.emit(tr("The open was stopped; the project is as it was"))
		return false
	return await _opened(envelope, reload, path)


## The switch to the project an open answered with, or its failure.
func _opened(envelope: IpcEnvelope, reload: bool, asked_path: String = "") -> bool:
	if envelope.type != "res":
		await _after_failure(envelope, reload, true)
		return false
	_noticed = ""
	var warnings := Messages.warnings_of(envelope.result)
	if reload:
		Session.stage_project_switch(envelope.result, warnings)
	else:
		Session.replace_project(envelope.result, warnings)
	var path: Variant = envelope.result.get("path", asked_path)
	if path is String and not (path as String).is_empty():
		_remember(path)
	if reload:
		_reload()
	return true


## A COYPU run opens as a new project. The backend holds the new, empty project even when the import fails, so the scene is
## reloaded in both cases, and a failure is shown after the reload (decision 4). The runs come from the reloaded scene's bootstrap.
func _open_run(path: String) -> void:
	_show_opening(_stem(path))
	var created := await _call("project.new", {}, OPEN_TIMEOUT_SEC)
	if created.type != "res":
		_hide_opening()
		await _after_failure(created, true, true)
		return
	Session.stage_project_switch(created.result, PackedStringArray())
	opened_run = {"path": path, "project_id": String(created.result.get("project_id", ""))}
	var imported := await _call("import.coypu", {"path": path}, IMPORT_TIMEOUT_SEC)
	_hide_opening()
	if imported.type != "res":
		Session.set_pending_message(_message(imported))
	else:
		Session.set_pending_status(import_warnings_text(imported.result))
	_reload()


## T-255: the warnings of an import as one status line, each through Messages from its key and arguments (as T-250's import dialog
## shows them), for example that the archive saved no run for some vehicles. "" when there is none. T-297: with the keyed warnings
## of each imported alignment, for example that the file names another CRS.
static func import_warnings_text(result: Dictionary) -> String:
	var warnings: Array = result.get("warnings", [])
	var refs: Array = result.get("warning_refs", [])
	var lines := PackedStringArray()
	for alignment: Dictionary in result.get("alignments", []):
		for ref: Dictionary in alignment.get("warning_refs", []):
			if not String(ref.get("key", "")).is_empty():
				lines.append(Messages.ref_text(ref))
	for index in maxi(warnings.size(), refs.size()):
		var ref: Dictionary = refs[index] if index < refs.size() and refs[index] is Dictionary else {}
		if index < warnings.size():
			lines.append(Messages.text(String(ref.get("key", "")), ref.get("args", {}), String(warnings[index])))
		else:
			lines.append(Messages.ref_text(ref))
	return "; ".join(lines)


## Plain Save: a project that has a file saves to it (`project.save` without a path, which is the project's own file); one
## that was never saved asks for a name first.
func _save_current() -> bool:
	if _own_path().is_empty():
		return await _save_as()
	return await _save_to("")


## The project's own file, or "" for a project that was never saved.
func _own_path() -> String:
	var stored: Variant = Session.project_state().get("path")
	return "" if stored == null else String(stored)


func _save_as() -> bool:
	var picked := await _pick_save()
	return false if picked.is_empty() else await _save_to(picked)


## The file the user picks to save to, with its extension, or "". The picker proposes the project's name, or `suggestion`.
func _pick_save(suggestion: String = "") -> String:
	var picked := await _pick(PICK_SAVE, suggestion)
	if not picked.is_empty() and not picked.to_lower().ends_with(SAVE_EXTENSION):
		picked += SAVE_EXTENSION
	return picked


## `path` is the file to save to; an empty path is the project's own file. `overwrite` names the replaced content the user agreed to
## lose (T-342). Settles [signal save_settled] whatever the outcome.
func _save_to(path: String, overwrite: String = "") -> bool:
	_saving = true
	_save_refused = false
	EventBus.status_message.emit(tr("Saving %s…") % _project_name())
	var params := {}
	if not path.is_empty():
		params["path"] = path
	if not overwrite.is_empty():
		params["overwrite"] = overwrite
	var envelope := await _call("project.save", params, OPEN_TIMEOUT_SEC)
	_saving = false
	if envelope.type != "res" and String(envelope.error.get("code", "")) == FILE_REPLACED:
		return await _save_over_replaced(path, envelope.error.get("args", {}))
	if envelope.type != "res":
		await _after_failure(envelope, true, _leaving)
		_save_refused = true
		if not _reloading:
			_failed_path = path
			_failed_dirty = bool(Session.project_state().get("dirty", false))
			_set_save_failure(_message(envelope))
		save_settled.emit(false)
		return false
	_noticed = ""
	_set_save_failure("")
	Session.set_project_state(envelope.result)
	_remember(String(envelope.result.get("path", path)))
	EventBus.status_message.emit(tr("Saved %s") % _project_name())
	for ref: Dictionary in envelope.result.get("warning_refs", []):
		if String(ref.get("key", "")) == STAYS_BEHIND_KEY:
			show_failure(Messages.ref_text(ref))
	if await Session.odbl_note_due():
		show_odbl_notice(Session.odbl_note())
	save_settled.emit(true)
	return true


## The backend refused to save over a file that another program put there (T-342): the user saves under another name, overwrites the
## content the refusal found, or cancels. The save that follows settles [signal save_settled]; without one it is settled here.
func _save_over_replaced(path: String, found: Dictionary) -> bool:
	var content := String(found.get("found", ""))
	_noticed = content
	var choice := await _ask_replaced(true, String(found.get("name", "")))
	if choice == ReplacedFileDialog.CHOICE_OVERWRITE:
		return await _save_to(path, content)
	if choice == ReplacedFileDialog.CHOICE_SAVE_AS:
		var picked := await _pick_save(tr("%s (my version)") % _project_name() + SAVE_EXTENSION)
		if not picked.is_empty():
			return await _save_to(picked)
	EventBus.status_message.emit(tr("%s was not saved") % _project_name())
	save_settled.emit(false)
	return false


## A failed `project.new`, `project.open` or `project.save` (decision 3): the client asks the backend which project it holds. A
## different one means a late reply changed it, so the scene reloads to mirror it, and the sentence waits for the reload. The
## sentence is shown in the message dialog when `as_dialog`, else in the status bar. `may_reload` is false at start-up.
func _after_failure(envelope: IpcEnvelope, may_reload: bool, as_dialog: bool) -> void:
	var sentence := _message(envelope)
	if may_reload:
		var got := await _call("project.get", {})
		if got.type == "res" and String(got.result.get("project_id", "")) != Session.project_id():
			Session.stage_project_switch(got.result, PackedStringArray())
			Session.set_pending_message(sentence)
			_reload()
			return
	if as_dialog:
		show_failure(sentence)
	else:
		EventBus.status_message.emit(sentence)


# --- the file picker, the opening window and the recent list ------------------------------------------------

## The file the user picks, or "" when the picker is cancelled. The pickers are native in the application
## (`use_native_dialog`, see [method _file_dialog]); the tests switch that off and emit `file_selected` or `canceled` themselves.
func _pick(kind: StringName, suggestion: String = "") -> String:
	if _pick_override.is_valid():
		var replaced: Variant = await _pick_override.call(kind)
		return String(replaced)
	_picking = true
	var dialog := _dialog_for(kind)
	# A native dialog takes an OS path, so the start folder is globalised (a user:// folder is not one).
	dialog.current_dir = ProjectSettings.globalize_path(start_folder(kind))
	if kind == PICK_SAVE:
		dialog.current_file = _suggested_file_name() if suggestion.is_empty() else suggestion
	var state := {"done": false, "path": ""}
	var on_chosen := func(path: String) -> void:
		state["path"] = path
		state["done"] = true
	var on_canceled := func() -> void:
		state["done"] = true
	dialog.file_selected.connect(on_chosen)
	dialog.canceled.connect(on_canceled)
	dialog.popup_file_dialog()
	while not bool(state["done"]):
		await _host.get_tree().process_frame
	dialog.file_selected.disconnect(on_chosen)
	dialog.canceled.disconnect(on_canceled)
	dialog.hide()
	_picking = false
	return String(state["path"])


func _dialog_for(kind: StringName) -> FileDialog:
	match kind:
		PICK_SAVE:
			return _save_dialog
		PICK_RUN:
			return _run_dialog
	return _open_dialog


func _suggested_file_name() -> String:
	return _project_name() + SAVE_EXTENSION


func _project_name() -> String:
	return String(Session.project_state().get("name", tr("Untitled")))


func _file_dialog(mode: FileDialog.FileMode, title_text: String, filter: String, description: String) -> FileDialog:
	var dialog := FileDialog.new()
	dialog.access = FileDialog.ACCESS_FILESYSTEM
	dialog.file_mode = mode
	dialog.use_native_dialog = true
	dialog.title = title_text
	dialog.add_filter(filter, description)
	_host.add_child(dialog)
	return dialog


## The modal "Opening <name>…" while `project.open` (or a run import) works (decision 2). It is centred in the window that holds the
## shell. Its position is the viewport's, because the window is embedded; the window's own screen position is not added. It
## has the dialogs' theme, so its text has the contrast of a dialog. It shows no button at first; an open that runs past
## [member progress_delay_sec] adds its progress and a Cancel (T-163 Part B).
func _show_opening(stem: String) -> void:
	if _opening == null or not is_instance_valid(_opening):
		_opening = AcceptDialog.new()
		_opening.title = tr("COYPU Builder")
		_opening.get_ok_button().hide()
		_opening.exclusive = true
		_opening.unresizable = true
		# No frame with a ✕, and Escape does not close it: the modal stays until the open ends (review item 1).
		_opening.borderless = true
		_opening.dialog_close_on_escape = false
		_host.add_child(_opening)
		# Connected after the dialog is in the tree, so this runs after the dialog's own close handler has hidden it.
		_opening.close_requested.connect(_keep_opening_open)
		# A custom button: it does not hide the dialog, which stays until the open ends.
		_opening_cancel = _opening.add_button(tr("Cancel"), false, OPENING_CANCEL_ACTION)
		_opening.custom_action.connect(_on_opening_action)
	_opening_stem = stem
	_open_progress_shown = false
	_open_progress = ""
	_open_stopping = false
	_opening_cancel.visible = false
	_opening_cancel.disabled = false
	_opening.dialog_text = _opening_text()
	_opening_wanted = true
	_place_opening(OPENING_HEIGHT_PX)


func _place_opening(height: int) -> void:
	var parent := _host.get_window()
	var size := Vector2i(OPENING_WIDTH_PX, height)
	var at := Vector2i(maxi(0, (parent.size.x - size.x) / 2), maxi(0, (parent.size.y - size.y) / 2))
	_opening_rect = Rect2i(at, size)
	_opening.popup(_opening_rect)


## The modal's text: "Opening <name>…", and once the progress shows, the open's progress or "Stopping…" below it.
func _opening_text() -> String:
	var text := tr("Opening %s…") % _opening_stem
	if _open_stopping:
		return text + "\n" + tr("Stopping…")
	if _open_progress_shown:
		return text + "\n" + (_open_progress if not _open_progress.is_empty() else tr("Reading the project…"))
	return text


## The open `job_id` has run for [member progress_delay_sec]: its progress and Cancel show, unless it has ended.
func _show_open_progress(job_id: String) -> void:
	if job_id != _open_job or not _opening_wanted:
		return
	_open_progress_shown = true
	_opening_cancel.visible = true
	_opening.dialog_text = _opening_text()
	_place_opening(OPENING_PROGRESS_HEIGHT_PX)


## A `job.progress` event: the open's, when its id is the open's, becomes the modal's progress line.
func _on_job_progress(job_id: String, progress: Dictionary) -> void:
	if job_id.is_empty() or job_id != _open_job:
		return
	_open_progress = open_progress_text(progress)
	if _opening_wanted and _open_progress_shown and not _open_stopping:
		_opening.dialog_text = _opening_text()


## The sentence of one `job.progress` of an open (T-163 Part B): its sources counted while they are read, else the project read.
static func open_progress_text(progress: Dictionary) -> String:
	var total: Variant = progress.get("total")
	if String(progress.get("phase", "")) == "sources" and total != null and int(total) > 0:
		var done := int(progress.get("done", 0))
		return TranslationServer.translate("Reading the data sources: %s of %s") % [Fmt.count(done), Fmt.count(int(total))]
	return TranslationServer.translate("Reading the project…")


func _on_opening_action(action: StringName) -> void:
	if action == OPENING_CANCEL_ACTION:
		cancel_open()


## Cancel of the opening modal (T-163 Part B): `job.cancel` for the open, and "Stopping…" until the open ends.
func cancel_open() -> void:
	if _open_job.is_empty() or _open_stopping:
		return
	_open_stopping = true
	_opening_cancel.disabled = true
	_opening.dialog_text = _opening_text()
	await _call("job.cancel", {"job_id": _open_job}, Backend.JOB_CANCEL_TIMEOUT_SEC)


func _end_open_job() -> void:
	_open_job = ""
	_open_stopping = false


## A close request of the opening modal shows it again while the open runs: only its Cancel stops an open (review item 1).
func _keep_opening_open() -> void:
	if _opening_wanted and not _opening.visible:
		_opening.popup(_opening_rect)


## Hides the modal and keeps the window for the next open: a window freed while its embedded updates are pending is an error.
func _hide_opening() -> void:
	_opening_wanted = false
	if _opening != null and is_instance_valid(_opening):
		_opening_cancel.visible = false
		_opening.hide()


func _stem(path: String) -> String:
	return _file_name(path).get_basename()


func _on_recent_chosen(id: int) -> void:
	if id >= 0 and id < _recent_paths.size():
		open_recent(_recent_paths[id])


## A project that `--read-only` opened is not remembered (T-343): another program shows many files so, and they would push the user's own out.
func _remember(path: String) -> void:
	if settings == null or path.is_empty() or is_read_only_start():
		return
	settings.push_recent(path)
	settings.save()
	publish_recent(path)


func _forget(path: String) -> void:
	if settings == null:
		return
	settings.remove_recent(path)
	settings.save()
	publish_recent()


## The Recent list for other programs (T-343). `used` is the open project's path when it was just opened or saved. Only the user's own
## settings are published, never those of a capture or a test.
func publish_recent(used: String = "") -> void:
	if settings == null or (settings.path() != UserSettings.DEFAULT_PATH and _recent_folder.is_empty()):
		return
	RecentProjectsFile.write(RecentProjectsFile.folder() if _recent_folder.is_empty() else _recent_folder, settings.recent_files(), used,
			String(Session.project_state().get("project_id", "")))


## Test seam: the folder the list for other programs is written to, whatever the settings.
func set_recent_folder(folder: String) -> void:
	_recent_folder = folder


func _reload() -> void:
	_reloading = true
	if _reload_override.is_valid():
		_reload_override.call()
		return
	_host.get_tree().reload_current_scene()


# --- the backend ----------------------------------------------------------------------------------------------

func _call(method: String, params: Dictionary, timeout_sec: float = DEFAULT_TIMEOUT_SEC) -> IpcEnvelope:
	if _request_override.is_valid():
		var replaced: Variant = await _request_override.call(method, params, timeout_sec)
		if replaced is IpcEnvelope:
			return replaced
	return await Backend.request(method, params, timeout_sec)


## The sentence a failed envelope shows (decision 3): the backend's message, or a plain sentence for a local failure.
func _message(envelope: IpcEnvelope) -> String:
	var code := String(envelope.error.get("code", ""))
	if sentence_by_code().has(code):
		return String(sentence_by_code()[code])
	var message := Messages.of_error(envelope.error)
	if message.is_empty():
		message = code if not code.is_empty() else ERROR_CODE_FALLBACK
	return message
