class_name ChecksGroup
extends BoxContainer
## The Checks group of the ribbon's Review tab (T-190; integration 7 moved it from Construct): the active pack of the selected mode (a
## dropdown that also lists the packs shipped with the app, those with their sources (T-285) before the examples, "Import rule pack…"
## and, with a pack active, "Import gauge…" (T-264) and "Pack details…" (T-266)), "Run checks" (Cancel while a run goes, with its
## progress), and the open issues by severity as one compact button that opens the issue list. In the docked ribbon the dropdown sits above the two buttons; in the compact one all three
## sit in one row. None of its controls takes the keyboard focus, as the ribbon's buttons do not (T-162).

## The count button was pressed: the shell shows the issue list.
signal list_requested()

const PACK_W := 150.0
const DOT_PX := 9.0
const NONE_ID := 0
const IMPORT_ID := 1
const IMPORT_GAUGE_ID := 2
const DETAILS_ID := 3
const FIRST_PACK_ID := 10
const PACK_PATTERNS := "*.yaml, *.yml"

var _checks: ChecksSession
var _pack: OptionButton
var _run: Button
var _count: Button
var _count_row: HBoxContainer
var _count_labels := {}
var _buttons_row: HBoxContainer
var _file_dialog: FileDialog
var _gauge_dialog: GaugeImportDialog
var _details_dialog: PackDetailsDialog
var _pack_ids := {}
var _compact := false


func _init() -> void:
	name = "ChecksGroup"
	vertical = true
	add_theme_constant_override(&"separation", 2)
	size_flags_vertical = Control.SIZE_SHRINK_CENTER | Control.SIZE_EXPAND
	_build()


## Binds the group to `checks`.
func setup(checks: ChecksSession) -> void:
	_checks = checks
	checks.packs_changed.connect(refresh)
	checks.changed.connect(_refresh_counts)
	checks.run_changed.connect(_refresh_run)
	Session.selection().changed.connect(refresh)
	EventBus.alignments_changed.connect(refresh)
	refresh()


## One row (the compact ribbon) or two (the docked one).
func set_compact(compact: bool) -> void:
	_compact = compact
	vertical = not compact


func pack_choice() -> OptionButton:
	return _pack


func run_button() -> Button:
	return _run


func count_button() -> Button:
	return _count


func file_dialog() -> FileDialog:
	return _file_dialog


## "Import gauge…"'s dialog (T-264).
func gauge_dialog() -> GaugeImportDialog:
	return _gauge_dialog


## "Pack details…"'s dialog (T-266).
func details_dialog() -> PackDetailsDialog:
	return _details_dialog


## The windows the group opens: the shell counts them as open dialogs.
func windows() -> Array[Window]:
	return [_file_dialog, _pack.get_popup(), _gauge_dialog, _gauge_dialog.file_dialog(), _details_dialog]


## Coroutine. Opens "Pack details…" for the active pack of the selected mode (T-266): its limits and gauges with their sources, read
## with `rules.details`; nothing without an active pack.
func open_pack_details() -> void:
	var mode := ChecksSession.selected_mode()
	var active := _checks.active_hash(mode) if _checks != null else ""
	if active.is_empty():
		return
	var envelope := await _checks.pack_details(active)
	if envelope != null and envelope.type == "res":
		_details_dialog.show_details(envelope.result)
	else:
		_details_dialog.show_error(Messages.of_error(envelope.error) if envelope != null else tr("The pack's details could not be read"))
	_details_dialog.popup_centered(Vector2i(PackDetailsDialog.WIDTH_PX, PackDetailsDialog.HEIGHT_PX))


## Opens "Import gauge…" for the active pack of the selected mode (T-264); nothing without one.
func open_gauge_import() -> void:
	var mode := ChecksSession.selected_mode()
	var active := _checks.active_hash(mode) if _checks != null else ""
	if active.is_empty():
		return
	_gauge_dialog.open_for(active, _checks.active_name(mode))


## The count button's text per severity, as `{error, warning, info}`: what a test reads.
func count_texts() -> Dictionary:
	var texts := {}
	for severity: String in ChecksSession.SEVERITIES:
		texts[severity] = (_count_labels[severity] as Label).text
	return texts


func refresh() -> void:
	if _checks == null:
		return
	var mode := ChecksSession.selected_mode()
	_pack.clear()
	_pack_ids.clear()
	var active := _checks.active_hash(mode)
	_pack.add_item(tr("No rule pack"), NONE_ID)
	var selected := 0
	var own: Array[Dictionary] = []
	var bundled: Array[Dictionary] = []
	var examples: Array[Dictionary] = []
	for pack: Dictionary in _checks.packs_for(mode):
		match String(pack.get("source", "")):
			ChecksSession.BUILTIN:
				examples.append(pack)
			ChecksSession.BUNDLED:
				bundled.append(pack)
			_:
				own.append(pack)
	var next_id := FIRST_PACK_ID
	for group: Array in [
		[tr("The project's packs"), own],
		[tr("Bundled packs (values with sources)"), bundled],
		[tr("Example packs (made-up values)"), examples],
	]:
		if (group[1] as Array).is_empty():
			continue
		_pack.add_separator(group[0])
		for pack: Dictionary in group[1]:
			_pack.add_item(String(pack.get("name", "")), next_id)
			_pack_ids[next_id] = String(pack.get("hash", ""))
			if String(pack.get("hash", "")) == active:
				selected = _pack.item_count - 1
			next_id += 1
	_pack.add_separator()
	_pack.add_item(tr("Import rule pack…"), IMPORT_ID)
	if not active.is_empty():
		# T-264: an outline from a DXF or a CSV, written into the active pack as a named gauge
		_pack.add_item(tr("Import gauge…"), IMPORT_GAUGE_ID)
		_pack.set_item_tooltip(_pack.item_count - 1, tr("Write a gauge outline from a DXF or a CSV into the active rule pack"))
		# T-266: the active pack's limits and gauges with their sources, read-only
		_pack.add_item(tr("Pack details…"), DETAILS_ID)
		_pack.set_item_tooltip(_pack.item_count - 1, tr("The active rule pack's limits and gauges with the source of each value"))
	_pack.select(selected)
	_pack.tooltip_text = (tr("The rule pack the %s designs are checked against") % ChecksSession.mode_title(mode)) + "\n" + (
		tr("No rule pack is active: nothing is checked. The example packs carry made-up values; the project's own pack governs.")
		if active.is_empty() else tr("%s (%s)") % [_checks.active_name(mode), ChecksSession.short_hash(active)])
	_refresh_run()
	_refresh_counts()


func _refresh_run() -> void:
	if _checks == null:
		return
	if _checks.is_running():
		var progress := _checks.progress()
		_run.text = tr("Cancel %s/%s") % [Fmt.count(progress.x), Fmt.count(progress.y)] if progress.y >= 0 else tr("Cancel")
		_run.tooltip_text = tr("The checks are running; cancel keeps the previous result")
	else:
		_run.text = tr("Run checks")
		_run.tooltip_text = tr("Check every design against the active rule packs")
	_run.disabled = not _checks.has_active_pack() and not _checks.is_running()


func _refresh_counts() -> void:
	if _checks == null:
		return
	var counts := _checks.open_counts()
	for severity: String in ChecksSession.SEVERITIES:
		(_count_labels[severity] as Label).text = Fmt.count(int(counts[severity]))
	_count.tooltip_text = tr("Open issues: %s errors, %s warnings, %s info. Show the issue list.") % [
		Fmt.count(int(counts[ChecksSession.ERROR])), Fmt.count(int(counts[ChecksSession.WARNING])), Fmt.count(int(counts[ChecksSession.INFO])),
	]
	_fit_count.call_deferred()


func _fit_count() -> void:
	if is_instance_valid(_count_row):
		_count.custom_minimum_size = _count_row.get_combined_minimum_size() + Vector2(12.0, 6.0)
		_count_row.position = Vector2(6.0, 3.0)


func _build() -> void:
	_pack = OptionButton.new()
	_pack.name = "Pack"
	_pack.focus_mode = Control.FOCUS_NONE
	_pack.clip_text = true
	_pack.fit_to_longest_item = false
	_pack.custom_minimum_size.x = PACK_W
	_pack.item_selected.connect(_on_pack_selected)
	add_child(_pack)
	_buttons_row = HBoxContainer.new()
	_buttons_row.name = "Buttons"
	_buttons_row.add_theme_constant_override(&"separation", 2)
	add_child(_buttons_row)
	_run = Button.new()
	_run.name = "Run"
	_run.theme_type_variation = &"RibbonButton"
	_run.focus_mode = Control.FOCUS_NONE
	_run.text = tr("Run checks")
	_run.pressed.connect(_on_run_pressed)
	_buttons_row.add_child(_run)
	_count = Button.new()
	_count.name = "Count"
	_count.theme_type_variation = &"RibbonButton"
	_count.focus_mode = Control.FOCUS_NONE
	_count.pressed.connect(list_requested.emit)
	_buttons_row.add_child(_count)
	_count_row = HBoxContainer.new()
	_count_row.name = "Counts"
	_count_row.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_count_row.add_theme_constant_override(&"separation", 3)
	_count.add_child(_count_row)
	for severity: String in ChecksSession.SEVERITIES:
		var dot := TextureRect.new()
		dot.texture = IssueList.severity_icon(severity)
		dot.stretch_mode = TextureRect.STRETCH_KEEP_CENTERED
		dot.custom_minimum_size = Vector2(DOT_PX, DOT_PX)
		dot.mouse_filter = Control.MOUSE_FILTER_IGNORE
		_count_row.add_child(dot)
		var label := Label.new()
		label.name = String(severity).capitalize()
		label.text = "0"
		label.mouse_filter = Control.MOUSE_FILTER_IGNORE
		_count_row.add_child(label)
		_count_labels[severity] = label
	_file_dialog = FileDialog.new()
	_file_dialog.name = "ImportRulePack"
	_file_dialog.title = tr("Import rule pack")
	_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_file_dialog.filters = PackedStringArray(["%s ; %s" % [PACK_PATTERNS, tr("Rule packs")]])
	_file_dialog.file_selected.connect(import_file)
	add_child(_file_dialog)
	_gauge_dialog = GaugeImportDialog.new()
	_gauge_dialog.name = "ImportGauge"
	_gauge_dialog.importer = func(pack: String, gauge: String, path: String, layer: String, make_default: bool) -> IpcEnvelope:
		return await _checks.import_gauge(pack, gauge, path, layer, make_default)
	_gauge_dialog.imported.connect(_on_gauge_imported)
	add_child(_gauge_dialog)
	_details_dialog = PackDetailsDialog.new()
	_details_dialog.name = "PackDetails"
	add_child(_details_dialog)
	_fit_count.call_deferred()


func _on_pack_selected(index: int) -> void:
	var id := _pack.get_item_id(index)
	if id == IMPORT_ID:
		refresh()
		_file_dialog.popup_centered_ratio(0.6)
		return
	if id == IMPORT_GAUGE_ID:
		refresh()
		open_gauge_import()
		return
	if id == DETAILS_ID:
		refresh()
		open_pack_details()
		return
	var mode := ChecksSession.selected_mode()
	var digest := String(_pack_ids.get(id, ""))
	if digest == _checks.active_hash(mode):
		return
	var envelope := await _checks.set_active_pack(mode, digest)
	_report(envelope)
	refresh()


func _on_run_pressed() -> void:
	if _checks.is_running():
		await _checks.cancel_run()
		return
	var envelope := await _checks.run_checks()
	if envelope != null and envelope.type != "res" and not Backend.is_cancelled(envelope):
		_report(envelope)


## Coroutine. Reads the pack at `path` and imports it; when it covers the selected mode it becomes that mode's pack. A refusal (its line
## and column) is shown in the status bar.
func import_file(path: String) -> void:
	var text := FileAccess.get_file_as_string(path)
	if text.is_empty() and FileAccess.get_open_error() != OK:
		EventBus.status_message.emit(tr("The rule pack could not be read: %s") % path.get_file())
		return
	var envelope := await _checks.import_pack(text, ChecksSession.selected_mode())
	_report(envelope)
	if envelope != null and envelope.type == "res":
		EventBus.status_message.emit(tr("Rule pack imported: %s") % String(envelope.result.get("name", "")))
	refresh()


func _on_gauge_imported(result: Dictionary) -> void:
	EventBus.status_message.emit(tr("Gauge imported: %s into %s") % [String(result.get("name", "")), String(result.get("pack_name", ""))])
	refresh()


func _report(envelope: IpcEnvelope) -> void:
	if envelope == null or envelope.type == "res":
		return
	var error := envelope.error
	EventBus.status_message.emit(Messages.of_error(error))
