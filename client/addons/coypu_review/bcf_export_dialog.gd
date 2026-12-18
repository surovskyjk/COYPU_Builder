class_name BcfExportDialog
extends ConfirmationDialog
## Export BCF… (T-230, contract 6): the selected topics or all of them, "Include open check issues", and the file. A file that exists
## is replaced only after a confirmation. OK emits [signal export_confirmed]; the editor runs the export as a job, whose progress and
## Cancel are on the ribbon's Export button.

signal export_confirmed(path: String, selected_only: bool, include_open_issues: bool, overwrite: bool)

const ALL := 0
const SELECTED := 1
const EXTENSIONS: Array[String] = ["bcf", "bcfzip"]
const FIELD_W := 340.0

var _scope := OptionButton.new()
var _issues := CheckBox.new()
var _path := LineEdit.new()
var _browse := Button.new()
var _file_dialog := FileDialog.new()
var _replace := ConfirmationDialog.new()
var _selected_count := 0


func _init() -> void:
	name = "BcfExportDialog"
	title = tr("Export BCF")
	ok_button_text = tr("Export")
	var column := VBoxContainer.new()
	column.add_theme_constant_override(&"separation", 6)
	add_child(column)
	_scope.name = "Scope"
	column.add_child(_scope)
	_issues.name = "IncludeIssues"
	_issues.text = tr("Include open check issues")
	_issues.tooltip_text = tr("Each open issue of the newest check run becomes a topic; a second export names the same topics")
	column.add_child(_issues)
	var row := HBoxContainer.new()
	column.add_child(row)
	_path.name = "Path"
	_path.placeholder_text = tr("The BCF file to write (.bcf or .bcfzip)")
	_path.custom_minimum_size.x = FIELD_W
	_path.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path.text_changed.connect(func(_text: String) -> void: _sync_ok())
	row.add_child(_path)
	_browse.name = "Browse"
	_browse.text = tr("Browse…")
	_browse.pressed.connect(func() -> void: _file_dialog.popup_centered_ratio(0.6))
	row.add_child(_browse)
	_file_dialog.name = "BcfFile"
	_file_dialog.title = tr("Export BCF")
	_file_dialog.file_mode = FileDialog.FILE_MODE_SAVE_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["*.bcf, *.bcfzip ; %s" % tr("BCF files")])
	_file_dialog.file_selected.connect(func(path: String) -> void:
		_path.text = path
		_sync_ok())
	add_child(_file_dialog)
	_replace.name = "Replace"
	_replace.title = tr("Replace the file?")
	_replace.ok_button_text = tr("Replace")
	_replace.confirmed.connect(func() -> void: _emit(true))
	add_child(_replace)
	confirmed.connect(_on_confirmed)


func scope_choice() -> OptionButton:
	return _scope


func issues_box() -> CheckBox:
	return _issues


func path_field() -> LineEdit:
	return _path


func file_dialog() -> FileDialog:
	return _file_dialog


func replace_dialog() -> ConfirmationDialog:
	return _replace


## The windows the dialog opens.
func windows() -> Array[Window]:
	return [self, _file_dialog, _replace, _scope.get_popup()]


## Opens the dialog: `selected` topics are chosen in the panel, `total` the project holds.
func open_for(selected: int, total: int) -> void:
	_selected_count = selected
	_scope.clear()
	_scope.add_item(tr_n("All topics (%s)", "All topics (%s)", total) % Fmt.count(total), ALL)
	_scope.add_item(tr_n("The selected topic (%s)", "The selected topics (%s)", selected) % Fmt.count(selected), SELECTED)
	_scope.set_item_disabled(1, selected == 0)
	_scope.select(SELECTED if selected > 0 else ALL)
	_sync_ok()
	popup_centered()


## Whether `path` names a BCF file: an absolute path ending in .bcf or .bcfzip.
static func is_bcf_path(path: String) -> bool:
	return path.is_absolute_path() and EXTENSIONS.has(path.get_extension().to_lower())


func _sync_ok() -> void:
	get_ok_button().disabled = not is_bcf_path(_path.text.strip_edges())


func _on_confirmed() -> void:
	var path := _path.text.strip_edges()
	if not is_bcf_path(path):
		return
	if FileAccess.file_exists(path):
		_replace.dialog_text = tr("%s exists. Replace it?") % path.get_file()
		_replace.popup_centered()
		return
	_emit(false)


func _emit(overwrite: bool) -> void:
	export_confirmed.emit(_path.text.strip_edges(), _scope.get_selected_id() == SELECTED, _issues.button_pressed, overwrite)
