class_name ReferencesPanel
extends AcceptDialog
## The References window (T-312, ADR 0032): every source of the project in one table, with its storage, size, state, revision and
## status; under the table, in plain words, where the selected one's files lie, who else sees them and what to do; and the actions:
## Embed or Link…, Reload, Locate, Show in folder and Details…. The window does not block the application, so it can stay open while the
## user works.

## "Pack project…", "Named folders…" and "Save project…" belong to the shell.
signal pack_requested()
signal folders_requested()
signal save_requested()

const COLUMN_NAME := 0
const COLUMN_KIND := 1
const COLUMN_STORAGE := 2
const COLUMN_SIZE := 3
const COLUMN_STATE := 4
const COLUMN_REVISION := 5
const COLUMN_STATUS := 6
const SIZE := Vector2i(1000, 560)
const SCREEN_SHARE := 0.95
const TABLE_MIN_PX := 170.0
## The words under the table keep their room, so the buttons do not move from one row to the next.
const WORDS_PX := 116.0
const FILES_NAMED := 3
const EMBED := &"embed"
const LINK := &"link"
const RELOAD := &"reload"
const TILED_KINDS: Array[String] = ["pointcloud", "reality_mesh"]  # a reload also makes their display tiles again
const LOCATE := &"locate"
const SHOW := &"show"
const DETAILS := &"details"
const ACTIONS: Array[StringName] = [EMBED, LINK, RELOAD, LOCATE, SHOW, DETAILS]

## The seam of "Show in folder": `func(path: String)`. A test sets it, so no file manager opens.
static var show_file_seam := Callable()

var _store: ReferenceStore
var _summary: Label
var _tree: Tree
var _words: VBoxContainer
var _place: Label
var _advice: Label
var _files: Label
var _problem: Label
var _busy_text: Label
var _buttons := {}
var _check: Button
var _info: ReferenceInfoDialog
var _link: ReferenceLinkDialog
var _locate_dialog: FileDialog
var _selected := ""
var _return_focus: Control


func _init(store: ReferenceStore) -> void:
	_store = store
	name = "ReferencesPanel"
	title = tr("References")
	visible = false
	exclusive = false
	dialog_hide_on_ok = true
	dialog_close_on_escape = true
	ok_button_text = tr("Close")
	wrap_controls = false
	_build()


func _ready() -> void:
	_store.changed.connect(_show)
	_store.busy_changed.connect(_update_buttons)
	EventBus.source_list_changed.connect(_show)
	visibility_changed.connect(_on_visibility_changed)
	_show()


## Opens the window, with the reference of `source_id` selected when one is named.
func open(source_id := "") -> void:
	if not visible:
		_return_focus = get_parent().get_viewport().gui_get_focus_owner() if get_parent() != null else null
	if not source_id.is_empty():
		_selected = source_id
	_say("")
	if not visible:
		popup_centered_clamped(SIZE, SCREEN_SHARE)
	else:
		grab_focus()
	_show()
	_tree.grab_focus()
	_store.refresh()


func tree() -> Tree:
	return _tree


func summary_text() -> String:
	return _summary.text


func place_text() -> String:
	return _place.text


## What the state of the selected reference asks for, or "".
func advice_text() -> String:
	return _advice.text if _advice.visible else ""


## The names of the selected reference's files, or "" for one file whose name the place already says.
func files_text() -> String:
	return _files.text if _files.visible else ""


func problem_text() -> String:
	return _problem.text if _problem.visible else ""


func action_button(action: StringName) -> Button:
	return _buttons[action]


func check_button() -> Button:
	return _check


func info_dialog() -> ReferenceInfoDialog:
	return _info


func link_dialog() -> ReferenceLinkDialog:
	return _link


func locate_dialog() -> FileDialog:
	return _locate_dialog


func selected_id() -> String:
	return _selected


## Selects the row of `source_id`, as a click does.
func select(source_id: String) -> void:
	_selected = source_id
	_show()


## Coroutine: what the button of `action` does.
func act(action: StringName) -> void:
	var entry := _store.reference(_selected)
	if entry.is_empty() or (_buttons[action] as Button).disabled:
		return
	_say("")
	match action:
		EMBED:
			_finish(await _store.set_storage(_selected, ReferenceText.EMBEDDED), tr("“%s” is now in the project file.") % _name_of(entry))
		LINK:
			_link.ask(entry, _store)
		RELOAD:
			var done := await _store.reload(_selected)
			_finish(done, "")
			_say_warnings(done["result"])
		LOCATE:
			_locate_dialog.title = tr("Where is “%s”? Choose the file, or a folder to look in") % _name_of(entry)
			var known := _store.paths_of(_selected)
			var start := known[0].get_base_dir() if not known.is_empty() else _store.project_path().get_base_dir()
			if DirAccess.dir_exists_absolute(start):
				_locate_dialog.current_dir = start
			_locate_dialog.popup_centered_ratio(0.6)
		SHOW:
			var path := await _store.first_file(_selected)
			if path.is_empty():
				_say(tr("The folder of this file is not known here. Locate… gives it a place again."))
			show_file(path)
		DETAILS:
			_info.ask(entry)


## Opens the file manager at `path`, with the file selected.
static func show_file(path: String) -> void:
	if path.is_empty():
		return
	if show_file_seam.is_valid():
		show_file_seam.call(path)
	else:
		OS.shell_show_in_file_manager(path)


## Coroutine: the user chose `path` for the selected reference: a folder to look in, or a file.
func locate_at(path: String, is_folder: bool) -> void:
	var entry := _store.reference(_selected)
	if entry.is_empty():
		return
	var files: Array = entry.get("files", [])
	var done: Dictionary
	if is_folder or files.size() != 1:
		done = await _store.locate(_selected, path if is_folder else path.get_base_dir())
	else:
		done = await _store.locate(_selected, "", {String((files[0] as Dictionary).get("name", "")): path})
	_finish(done, tr("“%s” was found.") % _name_of(entry))


# --- drawing --------------------------------------------------------------------------------------------------

func _show() -> void:
	if not is_inside_tree():
		return
	_summary.text = ReferenceText.summary(_store.project_bytes(), _store.embedded_bytes(), _store.linked_bytes())
	_tree.clear()
	var root := _tree.create_item()
	var entries := _store.references()
	if _store.reference(_selected).is_empty():
		_selected = String(_first_in_trouble(entries).get("source_id", ""))
	var chosen: TreeItem = null
	for entry in entries:
		var item := _tree.create_item(root)
		_fill_row(item, entry)
		if String(entry.get("source_id", "")) == _selected:
			chosen = item
	if chosen != null:
		_tree.set_block_signals(true)
		chosen.select(COLUMN_NAME)
		_tree.set_block_signals(false)
		_tree.scroll_to_item(chosen)
	_show_words()
	_update_buttons()


## The reference to begin with: the first that asks for something, else the first.
static func _first_in_trouble(entries: Array[Dictionary]) -> Dictionary:
	for entry in entries:
		if String(entry.get("storage", "")) == ReferenceText.LINKED and String(entry.get("state", "")) in ReferenceText.TROUBLED:
			return entry
	return entries[0] if not entries.is_empty() else {}


func _fill_row(item: TreeItem, entry: Dictionary) -> void:
	var info: Dictionary = entry.get("info", {})
	var linked := String(entry.get("storage", "")) == ReferenceText.LINKED
	item.set_metadata(COLUMN_NAME, String(entry.get("source_id", "")))
	var cells := {
		COLUMN_NAME: _name_of(entry),
		COLUMN_KIND: ReferenceText.kind(String(entry.get("kind", ""))),
		COLUMN_STORAGE: ReferenceText.storage(String(entry.get("storage", ""))),
		COLUMN_SIZE: ReferenceText.size(int(entry.get("bytes", 0))) if int(entry.get("bytes", 0)) > 0 else "",
		COLUMN_STATE: ReferenceText.state(entry) if linked else "",
		COLUMN_REVISION: String(info.get("revision", "")),
		COLUMN_STATUS: ReferenceText.status(String(info.get("status", ""))) if not String(info.get("status", "")).is_empty() else "",
	}
	for column: int in cells:
		item.set_text(column, cells[column])
		item.set_tooltip_text(column, cells[column])
	item.set_text_alignment(COLUMN_SIZE, HORIZONTAL_ALIGNMENT_RIGHT)
	item.set_custom_color(COLUMN_STATE, ThemeText.colour(_tree, ReferenceText.state_colour(entry)))


func _show_words() -> void:
	var entry := _store.reference(_selected)
	_advice.visible = false
	_files.visible = false
	if entry.is_empty():
		_place.text = tr("The project has no sources yet. Import… brings in terrain, imagery, point clouds, models and drawings, and each is listed here.")
		return
	_place.text = ReferenceText.place(entry)
	_advice.text = ReferenceText.advice(entry, _is_shown(_selected))
	_advice.visible = not _advice.text.is_empty()
	_advice.theme_type_variation = ReferenceText.state_colour(entry)
	var files: Array = entry.get("files", [])
	if files.size() > 1:
		var names := PackedStringArray()
		for file: Dictionary in files.slice(0, FILES_NAMED):
			names.append(String(file.get("name", "")))
		var rest := files.size() - names.size()
		var text := tr_n("%s file: %s", "%s files: %s", files.size()) % [Fmt.count(files.size()), ", ".join(names)]
		if rest > 0:
			text += tr(" and %s more") % Fmt.count(rest)
		_files.text = text
		_files.tooltip_text = "\n".join(files.map(func(file: Dictionary) -> String: return String(file.get("name", ""))))
		_files.visible = true


static func _is_shown(source_id: String) -> bool:
	for source: Dictionary in Session.sources():
		if String(source.get("id", "")) == source_id:
			return bool(source.get("available", true))
	return true


static func _name_of(entry: Dictionary) -> String:
	var source_name := String(entry.get("name", "")).strip_edges()
	return source_name if not source_name.is_empty() else TranslationServer.translate("Unnamed source")


## Which actions the selected reference offers. A button that cannot act now says why in its tooltip.
func _update_buttons() -> void:
	var entry := _store.reference(_selected)
	var working := _store.is_busy(_selected) or _store.is_busy("")
	_busy_text.visible = working
	_busy_text.text = tr("Looking at the files…") if _store.is_busy("") else tr("Working…")
	_check.disabled = working or not _store.has_linked()
	(_buttons[EMBED] as Button).visible = String(entry.get("storage", "")) == ReferenceText.LINKED
	(_buttons[LINK] as Button).visible = not (_buttons[EMBED] as Button).visible
	for action in ACTIONS:
		var why := refusal(action, entry)
		var button: Button = _buttons[action]
		button.disabled = working or not why.is_empty()
		button.tooltip_text = tips()[action] if why.is_empty() else tr("%s\n%s") % [tips()[action], why]


## Why `action` cannot run for `entry`, or "".
static func refusal(action: StringName, entry: Dictionary) -> String:
	if entry.is_empty():
		return TranslationServer.translate("Select a source first.")
	var linked := String(entry.get("storage", "")) == ReferenceText.LINKED
	var found := String(entry.get("state", ""))
	match action:
		EMBED:
			if found == ReferenceText.CHANGED:
				return TranslationServer.translate("The file changed. Reload it first, then embed it.")
			if found in ReferenceText.LOST:
				return TranslationServer.translate("The file is not found. Use Locate first.")
		LINK:
			if String(entry.get("storage", "")) != ReferenceText.EMBEDDED or (entry.get("files", []) as Array).is_empty():
				return TranslationServer.translate("This source has no file of its own.")
		RELOAD:
			if not linked:
				return TranslationServer.translate("Only a linked file can change outside the project.")
			if found in ReferenceText.LOST:
				return TranslationServer.translate("The file is not found. Use Locate first.")
			if found != ReferenceText.CHANGED and not String(entry.get("kind", "")) in TILED_KINDS:
				return TranslationServer.translate("The file has not changed.")
		LOCATE:
			if not linked:
				return TranslationServer.translate("Its data is in the project, so there is nothing to look for.")
		SHOW:
			if not linked:
				return TranslationServer.translate("Its data is in the project, so there is no file to show.")
			if found in ReferenceText.LOST:
				return TranslationServer.translate("The file is not found. Use Locate first.")
	return ""


## What each action does, for the tooltips.
static func tips() -> Dictionary:
	return {
		EMBED: TranslationServer.translate("Copies the files into the project file, which grows by their size. Nothing else is needed to open it."),
		LINK: TranslationServer.translate("Writes the files to a folder and keeps a link to them, so the project file gets smaller."),
		RELOAD: TranslationServer.translate("Reads the file again with the same settings and lists what changed. A point cloud or a photogrammetric mesh is also prepared for display again. Undo takes it back."),
		LOCATE: TranslationServer.translate("Shows the project where the file is now. Only a file with the same content is taken."),
		SHOW: TranslationServer.translate("Opens the file manager where the file lies."),
		DETAILS: TranslationServer.translate("Revision, status, author and the other notes others need to know about this source."),
	}


func _finish(done: Dictionary, sentence: String) -> void:
	if not bool(done["ok"]):
		_say(String(done["note"]))
	elif not sentence.is_empty():
		EventBus.status_message.emit(sentence)


## What the reading of a changed file warned about.
func _say_warnings(result: Dictionary) -> void:
	var refs: Array = result.get("warning_refs", [])
	var warnings: Array = result.get("warnings", [])
	var lines := PackedStringArray()
	for index in warnings.size():
		var ref: Dictionary = refs[index] if index < refs.size() else {}
		lines.append(Messages.text(String(ref.get("key", "")), ref.get("args", {}), String(warnings[index])))
	if not lines.is_empty():
		_say("\n".join(lines))


func _say(sentence: String) -> void:
	_problem.text = sentence
	_problem.visible = not sentence.is_empty()


func _on_row_selected() -> void:
	var item := _tree.get_selected()
	if item == null:
		return
	_selected = String(item.get_metadata(COLUMN_NAME))
	_say("")
	_show_words()
	_update_buttons()


func _on_check_pressed() -> void:
	_say("")
	_finish(await _store.check(), "")


func _on_link_confirmed(source_id: String, folder: String) -> void:
	var entry := _store.reference(source_id)
	_finish(await _store.set_storage(source_id, ReferenceText.LINKED, folder), tr("“%s” is now linked.") % _name_of(entry))


func _on_info_confirmed(source_id: String, info: Dictionary) -> void:
	_finish(await _store.set_info(source_id, info), "")


func _on_visibility_changed() -> void:
	if not visible and is_instance_valid(_return_focus) and _return_focus.is_visible_in_tree():
		_return_focus.grab_focus()


# --- building -------------------------------------------------------------------------------------------------

func _build() -> void:
	var margin := MarginContainer.new()
	margin.name = "Margin"
	for side: StringName in [&"margin_left", &"margin_right", &"margin_top", &"margin_bottom"]:
		margin.add_theme_constant_override(side, 12)
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	add_child(margin)
	var column := VBoxContainer.new()
	column.name = "Column"
	column.add_theme_constant_override(&"separation", 8)
	margin.add_child(column)

	var top := HBoxContainer.new()
	top.name = "Top"
	top.add_theme_constant_override(&"separation", 8)
	column.add_child(top)
	_summary = _wrapped("Summary", &"")
	_summary.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	top.add_child(_summary)
	_check = _button(top, "Check", tr("Check now"), tr("Looks at every linked file again: is it there, and is it still the same?"))
	_check.pressed.connect(_on_check_pressed)
	_button(top, "Folders", tr("Named folders…"), tr("The folders on this computer that links may name, such as a network drive. Opens Settings.")) \
		.pressed.connect(folders_requested.emit)
	_button(top, "Pack", tr("Pack project…"), tr("Writes the project with its linked files, to send to someone else.")).pressed.connect(pack_requested.emit)

	_tree = Tree.new()
	_tree.name = "References"
	_tree.columns = 7
	_tree.hide_root = true
	_tree.hide_folding = true
	_tree.select_mode = Tree.SELECT_ROW
	_tree.column_titles_visible = true
	_tree.auto_translate_mode = Node.AUTO_TRANSLATE_MODE_DISABLED  # a source's own name is not a word of the app
	_tree.focus_mode = Control.FOCUS_ALL
	_tree.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_tree.custom_minimum_size = Vector2(0.0, TABLE_MIN_PX)
	for spec: Array in [
		[COLUMN_NAME, tr("Name"), 0], [COLUMN_KIND, tr("Kind"), 110], [COLUMN_STORAGE, tr("Storage"), 110], [COLUMN_SIZE, tr("Size"), 84],
		[COLUMN_STATE, tr("State"), 150], [COLUMN_REVISION, tr("Revision"), 90], [COLUMN_STATUS, tr("Status", "document status"), 140],
	]:
		var index := int(spec[0])
		_tree.set_column_title(index, String(spec[1]))
		_tree.set_column_title_alignment(index, HORIZONTAL_ALIGNMENT_RIGHT if index == COLUMN_SIZE else HORIZONTAL_ALIGNMENT_LEFT)
		_tree.set_column_expand(index, int(spec[2]) == 0)
		_tree.set_column_clip_content(index, true)
		_tree.set_column_custom_minimum_width(index, int(spec[2]))
	_tree.item_selected.connect(_on_row_selected)
	_tree.item_activated.connect(act.bind(DETAILS))
	column.add_child(_tree)

	var scroll := ScrollContainer.new()
	scroll.name = "WordsScroll"
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.custom_minimum_size = Vector2(0.0, WORDS_PX)
	column.add_child(scroll)
	_words = VBoxContainer.new()
	_words.name = "Words"
	_words.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_words.add_theme_constant_override(&"separation", 6)
	scroll.add_child(_words)
	_advice = _wrapped("Advice", &"")
	_place = _wrapped("Place", &"")
	_files = _wrapped("Files", &"HintLabel")
	_files.mouse_filter = Control.MOUSE_FILTER_PASS
	for label: Label in [_advice, _place, _files]:
		_words.add_child(label)
	_problem = _wrapped("Problem", &"ErrorLabel")
	_problem.visible = false
	column.add_child(_problem)

	var row := HBoxContainer.new()
	row.name = "Actions"
	row.add_theme_constant_override(&"separation", 6)
	column.add_child(row)
	var titles := {
		EMBED: tr("Embed"), LINK: tr("Link…"), RELOAD: tr("Reload"), LOCATE: tr("Locate…"), SHOW: tr("Show in folder"), DETAILS: tr("Details…"),
	}
	for action in ACTIONS:
		var button := _button(row, "Button_%s" % action, titles[action], "")
		button.pressed.connect(act.bind(action))
		_buttons[action] = button
	_busy_text = Label.new()
	_busy_text.name = "Busy"
	_busy_text.theme_type_variation = &"HintLabel"
	_busy_text.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_busy_text.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	row.add_child(_busy_text)

	_info = ReferenceInfoDialog.new()
	_info.info_confirmed.connect(_on_info_confirmed)
	add_child(_info)
	_link = ReferenceLinkDialog.new()
	_link.link_confirmed.connect(_on_link_confirmed)
	_link.save_requested.connect(save_requested.emit)
	add_child(_link)
	_locate_dialog = FileDialog.new()
	_locate_dialog.name = "LocateDialog"
	_locate_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_locate_dialog.file_mode = FileDialog.FILE_MODE_OPEN_ANY
	_locate_dialog.file_selected.connect(func(path: String) -> void: locate_at(path, false))
	_locate_dialog.dir_selected.connect(func(path: String) -> void: locate_at(path, true))
	add_child(_locate_dialog)


func _button(row: HBoxContainer, node_name: String, text: String, tip: String) -> Button:
	var button := Button.new()
	button.name = node_name
	button.text = text
	button.tooltip_text = tip
	button.focus_mode = Control.FOCUS_ALL
	row.add_child(button)
	return button


func _wrapped(node_name: String, variation: StringName) -> Label:
	var label := Label.new()
	label.name = node_name
	label.theme_type_variation = variation
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.custom_minimum_size = Vector2(320.0, 0.0)
	return label
