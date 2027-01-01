class_name PackImportDialog
extends ConfirmationDialog
## "Import pack…" (T-261, ADR 0022 §3): a catalogue pack, a folder or a ZIP holding sections, items, assemblies, layout rules,
## rule packs and materials, imported into the project as one undoable command. Choosing the pack sends `catalogue.inspect_pack`, and the dialog
## shows its summary: the count of each kind, the modes its rule packs cover, the files it ignores, how many the project holds
## already, and each conflict, a project definition of the same kind and name with another text, by its id, each with Keep, Replace
## or Rename. "Make its rule packs active" sets `activate`. Import sends `catalogue.import_pack` with the choices; on success the
## dialog closes and [signal imported] carries the reply, so the library reads its catalogue again.
##
## The backend decides: the whole pack is refused on its first file that does not load, which the dialog shows by its key and its
## arguments ([method refusal_text]); a key it does not know shows the backend's sentence. The client never reads the pack's files.
##
## [member requester] is the test seam: `(method: String, params: Dictionary) -> IpcEnvelope`, a coroutine.
##
## T-264: the Pack field shows the pack's folder or ZIP by its name ([method pack_name_of]) and holds the full path in its tooltip; it
## shows the full path while it has the focus, for editing, and Enter inspects what it holds.
##
## T-266: "Bundled" beside Choose… lists the packs shipped with the app (`catalogue.bundled_packs`), each by its title with its
## description as the tooltip; choosing one inspects its folder, and Import is T-261's import of that folder.

## The pack was imported: the `catalogue.import_pack` reply.
signal imported(result: Dictionary)

const INSPECT_METHOD := "catalogue.inspect_pack"
const IMPORT_METHOD := "catalogue.import_pack"
const BUNDLED_METHOD := "catalogue.bundled_packs"
## The wire's kinds, in the order the summary lists them, and the choices of a conflict, in the order of the menu.
const KINDS: Array[String] = ["section", "item", "assembly", "layout", "rules", "material"]
const CHOICES: Array[String] = ["keep", "replace", "rename"]
const WIDTH_PX := 560
const LABEL_COLUMN_PX := 220

## `func(method: String, params: Dictionary) -> IpcEnvelope` (a coroutine). Tests replace it.
var requester: Callable = _backend_request

var _path: LineEdit
var _full_path := ""
var _choose: Button
var _bundled: MenuButton
var _bundled_packs: Array = []
var _file_dialog: FileDialog
var _summary: Label
var _conflicts_box: VBoxContainer
var _conflicts: GridContainer
var _activate: CheckBox
var _error: Label
var _inspected := {}
var _choices := {}  # conflict id -> OptionButton
var _running := false


func _init() -> void:
	title = tr("Import pack")
	ok_button_text = tr("Import")
	cancel_button_text = tr("Cancel")
	dialog_hide_on_ok = false
	exclusive = true
	min_size = Vector2i(WIDTH_PX, 0)
	_build()
	confirmed.connect(_on_confirmed)


# --- pure helpers (unit-tested) ----------------------------------------------------------------------------

## The name of a kind as the summary shows it, for `count` definitions, with the plural form the count takes (T-268, F382).
static func kind_label(kind: String, count: int) -> String:
	match kind:
		"section":
			return TranslationServer.translate_plural("%s section", "%s sections", count) % Fmt.count(count)
		"item":
			return TranslationServer.translate_plural("%s item", "%s items", count) % Fmt.count(count)
		"assembly":
			return TranslationServer.translate_plural("%s assembly", "%s assemblies", count) % Fmt.count(count)
		"layout":
			return TranslationServer.translate_plural("%s layout rule", "%s layout rules", count) % Fmt.count(count)
		"rules":
			return TranslationServer.translate_plural("%s rule pack", "%s rule packs", count) % Fmt.count(count)
		"material":
			return TranslationServer.translate_plural("%s material", "%s materials", count) % Fmt.count(count)
	return "%s %s" % [Fmt.count(count), kind]


## The summary of a `catalogue.inspect_pack` reply, one line each: the counts by kind, the modes of its rule packs, the definitions
## the project holds already, the files it ignores and the number of conflicts.
static func summary_lines(result: Dictionary) -> PackedStringArray:
	var counts := {}
	for entry: Variant in result.get("counts", []):
		if entry is Dictionary:
			counts[String(entry.get("kind", ""))] = int(entry.get("count", 0))
	var parts := PackedStringArray()
	for kind: String in KINDS:
		if kind == "material" and int(counts.get(kind, 0)) == 0:
			continue  # few packs have any
		parts.append(kind_label(kind, int(counts.get(kind, 0))))
	var lines := PackedStringArray([", ".join(parts)])
	var modes: Array = result.get("modes", [])
	if not modes.is_empty():
		var names := PackedStringArray()
		for mode: Variant in modes:
			names.append(String(mode))
		lines.append(TranslationServer.translate("Rule packs for: %s") % ", ".join(names))
	var held := int(result.get("held", 0))
	if held > 0:
		lines.append(TranslationServer.translate_plural("%s definition the project holds already, unchanged",
				"%s definitions the project holds already, unchanged", held) % Fmt.count(held))
	var ignored: Array = result.get("ignored", [])
	if not ignored.is_empty():
		lines.append(TranslationServer.translate_plural("%s file ignored, outside the kind folders", "%s files ignored, outside the kind folders",
				ignored.size()) % Fmt.count(ignored.size()))
	var conflicts: Array = result.get("conflicts", [])
	if conflicts.is_empty():
		lines.append(TranslationServer.translate("No conflicts with the project."))
	else:
		lines.append(TranslationServer.translate_plural("%s conflict: the project holds this one with another text.",
				"%s conflicts: the project holds these with another text.", conflicts.size()) % Fmt.count(conflicts.size()))
	return lines


## The label of a choice in a conflict's menu.
static func choice_label(choice: String) -> String:
	match choice:
		"keep":
			return TranslationServer.translate("Keep the project's")
		"replace":
			return TranslationServer.translate("Replace with the pack's")
		"rename":
			return TranslationServer.translate("Rename the pack's")
	return choice


## The params of `catalogue.import_pack`: the pack's path, each conflict's choice by its id, and whether its rule packs become active.
static func import_params(path: String, choices: Dictionary, activate: bool) -> Dictionary:
	var conflicts := {}
	for id: Variant in choices.keys():
		conflicts[String(id)] = String(choices[id])
	return {"path": path, "conflicts": conflicts, "activate": activate}


## The sentence a refusal of the inspection or the import shows: the dialog's template of its key with its arguments filled, else the
## backend's own. Read by key and code, never by the English.
static func refusal_text(error: Dictionary) -> String:
	var key := String(error.get("key", "")) if error.get("key") is String else ""
	var args: Dictionary = error.get("args", {}) if error.get("args") is Dictionary else {}
	var template := template_of(key)
	if not template.is_empty():
		return Messages.fill(template, args)
	match String(error.get("code", "")):
		"E_NO_PROJECT":
			return TranslationServer.translate("Open or create a project first.")
		"E_READ_ONLY":
			return TranslationServer.translate("The project is open read-only, so no pack can be imported into it.")
		"E_BUSY":
			return TranslationServer.translate("The calculation service is busy. Try again in a moment.")
		"E_TIMEOUT", "E_DISCONNECTED":
			return TranslationServer.translate("The calculation service did not answer. Wait for it to reconnect, then try again.")
	return Messages.of_error(error)


## The dialog's template of a refusal key, with `{name}` for each argument; "" for a key it does not know.
static func template_of(key: String) -> String:
	match key:
		"pack.invalid_file":
			return TranslationServer.translate("The pack's file {file} does not load, so nothing was imported: {reason}")
		"pack.no_file":
			return TranslationServer.translate("The folder or file {name} cannot be found. Choose it again.")
		"pack.not_a_pack":
			return TranslationServer.translate("{name} is neither a folder nor a ZIP. Choose the pack's folder or its ZIP.")
		"pack.empty":
			return TranslationServer.translate("{name} holds no definitions: a pack keeps them in sections/, items/, assemblies/, layouts/, rules/ or materials/.")
		"pack.unsafe_name":
			return TranslationServer.translate("The pack names a file outside itself, {file}, so it was not read.")
		"pack.duplicate":
			return TranslationServer.translate("The pack holds two different definitions named {name}: {other} and {file}.")
		"pack.conflict_unresolved":
			return TranslationServer.translate("Choose Keep, Replace or Rename for each conflict.")
		"pack.activate_twice":
			return TranslationServer.translate("The pack holds two rule packs for {mode}. Import it without making them active, then choose one.")
		"pack.replace_breaks":
			return TranslationServer.translate("Replacing the definition of {name} breaks it, so nothing was imported: {reason}")
	return ""


## The name the Pack field shows for `path`: its last folder's or file's name, with no trailing separator; the path itself when it has
## no name.
static func pack_name_of(path: String) -> String:
	var trimmed := path.strip_edges().replace("\\", "/")
	while trimmed.length() > 1 and trimmed.ends_with("/"):
		trimmed = trimmed.left(trimmed.length() - 1)
	var name_part := trimmed.get_file()
	return name_part if not name_part.is_empty() else path.strip_edges()


# --- the dialog ---------------------------------------------------------------------------------------------

## Opens the dialog empty, or on the pack at `path`, which it inspects. The bundled packs are read again.
func open(path := "") -> void:
	_set_full_path(path)
	_clear()
	popup_centered(Vector2i(WIDTH_PX, 0))
	await refresh_bundled()
	if not path.is_empty():
		await inspect(path)


## Coroutine. Reads the bundled packs (`catalogue.bundled_packs`) into the Bundled menu; with none, or a refusal, the menu is off.
func refresh_bundled() -> void:
	var envelope: IpcEnvelope = await requester.call(BUNDLED_METHOD, {})
	_bundled_packs = (envelope.result.get("packs", []) as Array) if envelope != null and envelope.type == "res" else []
	var popup := _bundled.get_popup()
	popup.clear()
	for index in _bundled_packs.size():
		var pack: Dictionary = _bundled_packs[index]
		popup.add_item(bundled_label(pack), index)
		popup.set_item_tooltip(index, String(pack.get("description", "")))
	_bundled.disabled = _bundled_packs.is_empty()


## The titles of the packs shipped with the app, by folder: they are the app's own words, so they are translated (T-315).
static func bundled_titles() -> Dictionary:
	return {
		"cz_rail": TranslationServer.translate("CZ heavy rail"),
		"cz_tram": TranslationServer.translate("CZ tram"),
		"cz_street": TranslationServer.translate("Czech street and tram signs"),
		"cz_trolleybus": TranslationServer.translate("CZ trolleybus"),
		"example_materials": TranslationServer.translate("Example materials"),
	}


## The label of a bundled pack in the menu: its title, and its folder's name when that differs.
static func bundled_label(pack: Dictionary) -> String:
	var folder := String(pack.get("name", ""))
	var title_text := String(bundled_titles().get(folder, pack.get("title", "")))
	if title_text.is_empty() or title_text == folder:
		return folder
	return TranslationServer.translate("%s (%s)") % [title_text, folder]


## Coroutine. Inspects the bundled pack `index` of the menu, as choosing its folder would.
func choose_bundled(index: int) -> void:
	if index < 0 or index >= _bundled_packs.size():
		return
	await inspect(String((_bundled_packs[index] as Dictionary).get("path", "")))


func bundled_button() -> MenuButton:
	return _bundled


func bundled_packs() -> Array:
	return _bundled_packs


## Coroutine. Sends `catalogue.inspect_pack` for `path` and shows its summary and conflicts, or its refusal.
func inspect(path: String) -> void:
	_set_full_path(path)
	_clear()
	if path.strip_edges().is_empty():
		return
	var envelope: IpcEnvelope = await requester.call(INSPECT_METHOD, {"path": path})
	if envelope == null or envelope.type != "res":
		_show_error(refusal_text(envelope.error if envelope != null else {}))
		return
	_inspected = envelope.result
	_summary.text = "\n".join(summary_lines(_inspected))
	_activate.disabled = (_inspected.get("modes", []) as Array).is_empty()
	_fill_conflicts(_inspected.get("conflicts", []))
	get_ok_button().disabled = false


## Coroutine. Sends `catalogue.import_pack` with the chosen conflicts; on success the dialog closes and [signal imported] fires.
func import_pack() -> void:
	if _running or _inspected.is_empty():
		return
	_running = true
	get_ok_button().disabled = true
	var choices := {}
	for id: Variant in _choices.keys():
		var menu := _choices[id] as OptionButton
		choices[id] = CHOICES[menu.selected]
	var envelope: IpcEnvelope = await requester.call(IMPORT_METHOD, import_params(_full_path, choices, _activate.button_pressed))
	_running = false
	get_ok_button().disabled = false
	if envelope == null or envelope.type != "res":
		_show_error(refusal_text(envelope.error if envelope != null else {}))
		return
	hide()
	imported.emit(envelope.result)


func path_edit() -> LineEdit:
	return _path


## The path of the pack the dialog inspects, as the user chose or typed it.
func full_path() -> String:
	return _full_path


func _set_full_path(path: String) -> void:
	_full_path = path.strip_edges()
	_show_name()


## The field shows the pack's name, its tooltip the full path; while the field has the focus it shows the path, for editing.
func _show_name() -> void:
	if _path.has_focus():
		_path.text = _full_path
		_path.caret_column = _full_path.length()
	else:
		_path.text = pack_name_of(_full_path) if not _full_path.is_empty() else ""
		_path.caret_column = 0
	_path.tooltip_text = _full_path if not _full_path.is_empty() else tr("A pack's folder or its ZIP")


## A path typed and left without Enter is inspected as Enter would; else the field shows the name again.
func _on_path_left() -> void:
	if _path.text.strip_edges() != _full_path:
		inspect(_path.text)
	else:
		_show_name()


func summary_label() -> Label:
	return _summary


func error_label() -> Label:
	return _error


func activate_box() -> CheckBox:
	return _activate


## The menu of the conflict `id`, or null when the pack has no such conflict.
func conflict_menu(id: String) -> OptionButton:
	return _choices.get(id) as OptionButton


func _build() -> void:
	var body := VBoxContainer.new()
	body.name = "Body"
	add_child(body)
	var row := HBoxContainer.new()
	var caption := Label.new()
	caption.text = tr("Pack")
	caption.custom_minimum_size.x = 60
	row.add_child(caption)
	_path = LineEdit.new()
	_path.name = "Path"
	_path.placeholder_text = tr("A pack's folder or its ZIP")
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.text_submitted.connect(func(text: String) -> void: inspect(text))
	_path.focus_entered.connect(func() -> void:
		_path.text = _full_path
		_path.caret_column = _full_path.length())
	_path.focus_exited.connect(_on_path_left)
	row.add_child(_path)
	_choose = Button.new()
	_choose.name = "Choose"
	_choose.text = tr("Choose…")
	_choose.tooltip_text = tr("Choose the pack's folder or its ZIP.")
	_choose.pressed.connect(_on_choose_pressed)
	row.add_child(_choose)
	_bundled = MenuButton.new()
	_bundled.name = "Bundled"
	_bundled.text = tr("Bundled ▾")
	_bundled.flat = false
	_bundled.tooltip_text = tr("A pack shipped with the app")
	_bundled.disabled = true
	_bundled.get_popup().id_pressed.connect(func(id: int) -> void: choose_bundled(id))
	row.add_child(_bundled)
	body.add_child(row)
	_summary = Label.new()
	_summary.name = "Summary"
	_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_summary.custom_minimum_size.x = WIDTH_PX - 40
	body.add_child(_summary)
	_conflicts_box = VBoxContainer.new()
	_conflicts_box.name = "Conflicts"
	_conflicts = GridContainer.new()
	_conflicts.columns = 2
	_conflicts_box.add_child(_conflicts)
	body.add_child(_conflicts_box)
	_activate = CheckBox.new()
	_activate.name = "Activate"
	_activate.text = tr("Make its rule packs active")
	_activate.tooltip_text = tr("Each of the pack's rule packs becomes the active one of its modes, and the layout rules of those modes run again.")
	body.add_child(_activate)
	_error = Label.new()
	_error.name = "Error"
	_error.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_error.custom_minimum_size.x = WIDTH_PX - 40
	_error.theme_type_variation = &"ErrorLabel"
	_error.visible = false
	body.add_child(_error)
	_file_dialog = FileDialog.new()
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_ANY
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["*.zip ; %s" % tr("Pack ZIP")])
	_file_dialog.file_selected.connect(func(chosen: String) -> void: inspect(chosen))
	_file_dialog.dir_selected.connect(func(chosen: String) -> void: inspect(chosen))
	add_child(_file_dialog)


func _clear() -> void:
	_inspected = {}
	_summary.text = ""
	_error.visible = false
	_error.text = ""
	_activate.button_pressed = false
	_activate.disabled = true
	for child: Node in _conflicts.get_children():
		_conflicts.remove_child(child)
		child.queue_free()
	_choices.clear()
	_conflicts_box.visible = false
	get_ok_button().disabled = true


func _fill_conflicts(conflicts: Array) -> void:
	for conflict: Variant in conflicts:
		if not conflict is Dictionary:
			continue
		var id := String(conflict.get("id", ""))
		var label := Label.new()
		label.text = tr("%s (%s)") % [id, String(conflict.get("file", ""))]
		label.custom_minimum_size.x = LABEL_COLUMN_PX
		label.clip_text = true
		label.tooltip_text = id
		_conflicts.add_child(label)
		var menu := OptionButton.new()
		menu.name = "Choice_%s" % id.replace("/", "_")
		for choice: String in CHOICES:
			menu.add_item(choice_label(choice))
		menu.selected = 0
		_conflicts.add_child(menu)
		_choices[id] = menu
	_conflicts_box.visible = not _choices.is_empty()


func _show_error(text: String) -> void:
	_error.text = text
	_error.visible = true


func _on_choose_pressed() -> void:
	_file_dialog.popup_centered_ratio(0.6)


func _on_confirmed() -> void:
	import_pack()


func _backend_request(method: String, params: Dictionary) -> IpcEnvelope:
	return await Backend.request(method, params)
