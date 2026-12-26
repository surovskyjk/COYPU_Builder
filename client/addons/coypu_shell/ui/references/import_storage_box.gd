class_name ImportStorageBox
extends VBoxContainer
## Where an import keeps its files (T-312, ADR 0032 point 2): embedded in the project file, or linked. Each choice says what it costs and
## who else sees the data, and the one the backend would take by itself for this size is marked. For a link the box says where the file
## lies seen from the project, and offers to copy a file from elsewhere beside the project. That copy, and any link others can follow,
## needs a saved project, so the box says so and offers to save it.

signal save_requested()

const WRAP_PX := 420.0

var _store: ReferenceStore
var _paths := PackedStringArray()
var _bytes := 0
var _embed: CheckBox
var _embed_note: Label
var _link: CheckBox
var _link_note: Label
var _where: Label
var _beside: CheckBox
var _save: Button


func _init() -> void:
	name = "ImportStorage"
	add_theme_constant_override(&"separation", 4)
	var group := ButtonGroup.new()
	_embed = _choice("Embed", group)
	_embed_note = _note()
	_link = _choice("Link", group)
	_link_note = _note()
	_where = _note()
	_beside = CheckBox.new()
	_beside.name = "Beside"
	_beside.toggled.connect(func(_on: bool) -> void: _refresh())
	add_child(_beside)
	_save = Button.new()
	_save.name = "SaveFirst"
	_save.text = tr("Save the project…")
	_save.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	_save.pressed.connect(save_requested.emit)
	add_child(_save)


## `store` tells where the project lies and which named folders this computer has.
func bind(store: ReferenceStore) -> void:
	_store = store
	EventBus.project_state_changed.connect(_refresh)
	_store.changed.connect(_refresh)


## Shows the choice for the files `paths` of `bytes`. `proposed` is the storage the backend would take by itself, and `present` the one
## of the source that is imported again, or "".
func show_for(paths: PackedStringArray, bytes: int, proposed: String, present: String) -> void:
	_paths = paths
	_bytes = bytes
	var mark := tr("%s (recommended for this size)")
	var link_is_default := proposed == ReferenceText.LINKED
	_embed.text = tr("Embed in the project file") if link_is_default else mark % tr("Embed in the project file")
	_link.text = mark % tr("Link to the file") if link_is_default else tr("Link to the file")
	_beside.set_pressed_no_signal(false)
	var start := present if not present.is_empty() else proposed
	_link.button_pressed = start == ReferenceText.LINKED
	_embed.button_pressed = start != ReferenceText.LINKED
	_refresh()


## `{storage, place}` for `import.run`.
func choice() -> Dictionary:
	if _embed.button_pressed:
		return {"storage": ReferenceText.EMBEDDED}
	return {"storage": ReferenceText.LINKED, "place": "beside" if _beside.visible and not _beside.disabled and _beside.button_pressed else "in_place"}


func embed_choice() -> CheckBox:
	return _embed


func link_choice() -> CheckBox:
	return _link


func beside_check() -> CheckBox:
	return _beside


func save_button() -> Button:
	return _save


## What each choice means, as the box says it: the two notes, then where the file lies.
func texts() -> PackedStringArray:
	return PackedStringArray([_embed_note.text, _link_note.text, _where.text if _where.visible else ""])


func _refresh() -> void:
	if _store == null:
		return
	var linked := _link.button_pressed
	var project := _store.project_path()
	_embed_note.text = tr("The project file grows by about %s. Others see the data without any other file.") % ReferenceText.size(_bytes)
	_link_note.text = tr("The project file stays small. Others need the file too, and a change of it can be taken over with Reload.")
	_where.visible = linked
	var place := _place(project)
	var elsewhere := String(place["root"]) != ReferenceText.PROJECT_ROOT
	_beside.visible = linked and elsewhere
	_beside.disabled = project.is_empty()
	_beside.text = (
		tr("Copy it beside the project, to the folder “%s”") % ReferencePlaces.copies_folder(project).get_file()
		if not project.is_empty()
		else tr("Copy it beside the project")
	)
	_save.visible = linked and project.is_empty()
	_where.theme_type_variation = &"HintLabel"
	if project.is_empty():
		_where.theme_type_variation = &"WarningLabel"
		_where.text = tr("The project has not been saved yet, so the link can hold only for this computer. Save the project first, and others can follow it too.")
	elif not elsewhere:
		_where.text = tr("The file is in the project's folder: %s. Others see it when they get the whole folder.") % String(place["path"])
	elif _beside.button_pressed:
		_where.text = tr("A copy goes beside the project, and the project links the copy. Others see it when they get the whole folder.")
	elif not String(place["root"]).is_empty():
		_where.text = tr("The file is in the named folder “%s”: %s. Others see it once they set that folder on their computer.") % [place["root"], place["path"]]
	else:
		_where.theme_type_variation = &"WarningLabel"
		_where.text = tr("The file is outside the project's folder and in no named folder. Others have to show where it is, with Locate.")


## Where the files lie, seen from the project: the first that is outside its folder stands for all.
func _place(project: String) -> Dictionary:
	var found := {"root": ReferenceText.PROJECT_ROOT, "path": ""}
	for path in _paths:
		var place := ReferencePlaces.seen_from(path, project, _store.folders())
		if String(place["root"]) != ReferenceText.PROJECT_ROOT:
			return place
		if String(found["path"]).is_empty():
			found = place
	return found


func _choice(node_name: String, group: ButtonGroup) -> CheckBox:
	var box := CheckBox.new()
	box.name = node_name
	box.button_group = group
	box.toggled.connect(func(_on: bool) -> void: _refresh())
	add_child(box)
	return box


func _note() -> Label:
	var label := Label.new()
	label.theme_type_variation = &"HintLabel"
	label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	label.custom_minimum_size = Vector2(WRAP_PX, 0)
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_child(label)
	return label
