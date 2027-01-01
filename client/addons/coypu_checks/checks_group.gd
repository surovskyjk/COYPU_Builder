class_name ChecksGroup
extends HBoxContainer
## The ribbon's controls of the checks (T-190), which [RibbonRows] places (T-347): "Run checks" (Cancel while a run goes, with its progress),
## the choice of the active pack of the selected mode (it also lists the packs shipped with the app, those with their sources (T-285)
## before the examples, "Import rule pack…" and, with a pack active, "Import gauge…" (T-264) and "Pack details…" (T-266)), and
## the open issues, whose button opens the issue list. None takes the keyboard focus, as the ribbon's buttons do not (T-162).

## The count button was pressed: the shell shows the issue list.
signal list_requested()

const PACK_W := 150.0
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
var _file_dialog: FileDialog
var _gauge_dialog: GaugeImportDialog
var _details_dialog: PackDetailsDialog
var _pack_ids := {}


func _init() -> void:
	name = "ChecksGroup"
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


## The controls by the ids of [RibbonRows].
func ribbon_controls() -> Dictionary:
	return {&"checks.run": _run, &"checks.packs": _pack, &"checks.issues": _count}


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
			DataText.add_item(_pack, String(pack.get("name", "")), next_id)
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
	var total := 0
	for severity: String in ChecksSession.SEVERITIES:
		total += int(counts[severity])
	_count.text = tr("Issues (%s)") % Fmt.count(total) if total > 0 else tr("Issues")
	_count.tooltip_text = tr("Open issues: %s. Show the issue list.") % ChecksSession.counts_text(counts)


func _build() -> void:
	_pack = OptionButton.new()
	_pack.name = "Pack"
	_pack.focus_mode = Control.FOCUS_NONE
	_pack.clip_text = true
	_pack.fit_to_longest_item = false
	_pack.custom_minimum_size.x = PACK_W
	_pack.item_selected.connect(_on_pack_selected)
	add_child(_pack)
	_run = Button.new()
	_run.name = "Run"
	_run.theme_type_variation = &"RibbonButton"
	_run.focus_mode = Control.FOCUS_NONE
	_run.text = tr("Run checks")
	_run.pressed.connect(_on_run_pressed)
	add_child(_run)
	_count = Button.new()
	_count.name = "Count"
	_count.theme_type_variation = &"RibbonButton"
	_count.focus_mode = Control.FOCUS_NONE
	_count.pressed.connect(list_requested.emit)
	add_child(_count)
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
