extends GdUnitTestSuite
## The variants UI (T-182): the switcher (its list, the preferred mark, a switch that reads the views again without reopening, its
## fixed width), the status bar's variant label, the Variants dialog (its columns and each action as one command; Delete asks first
## and says how many design objects go), the Compare dialog (the backend's counts, the rows, the filter, and Enter activating the
## variant that holds the object, selecting it and flying to it) and Escape returning the focus. The requests go through scripted
## seams ([method Session.set_design_request_override], [method Session.set_mirror_request_override]).

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _BASE := "v-base"
const _OTHER := "v-other"
const _DESIGN := {"alignment_id": "d-base", "name": "Synthetic design", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 900.0, "length": 900.0, "warnings": [], "profile_idealised": false, "design": true}

var _replies: Dictionary = {}
var _requests: Array[Dictionary] = []
var _mirror: Array[String] = []
var _statuses := PackedStringArray()
var _opened := 0
var _window_size := Vector2i.ZERO
var _variants: Array = []
var _active := _BASE


func before_test() -> void:
	_replies = {}
	_requests = []
	_mirror = []
	_statuses = PackedStringArray()
	_opened = 0
	_window_size = get_window().size
	_active = _BASE
	_variants = [
		{"id": _BASE, "name": "Base", "preferred": true, "parent_id": null, "created": "2026-12-01T09:00:00+00:00", "note": "",
			"design_rows": 3},
		{"id": _OTHER, "name": "Option B", "preferred": false, "parent_id": _BASE, "created": "2026-12-02T10:30:00+00:00",
			"note": "Lower gradient", "design_rows": 2},
	]
	_replies["variant.list"] = func(_params: Dictionary) -> IpcEnvelope:
		return _res({"active": _active, "variants": _variants.duplicate(true)})
	_replies["variant.activate"] = func(params: Dictionary) -> IpcEnvelope:
		_active = String(params["id"])
		return _res({"id": _active})
	Session.set_design_request_override(_seam)
	Session.set_mirror_request_override(_mirror_seam)
	Session.set_source_request_override(func(_method: String, _params: Dictionary) -> IpcEnvelope:
		return _res({"sources": []}))
	EventBus.status_message.connect(_record_status)
	EventBus.project_changed.connect(_count_open)


func after_test() -> void:
	EventBus.status_message.disconnect(_record_status)
	EventBus.project_changed.disconnect(_count_open)
	Session.selection().clear()
	Session.replace_project({"project_id": "", "crs": null, "base_point": null, "alignments": []}, PackedStringArray())
	await _settle()
	Session.set_design_request_override(Callable())
	Session.set_mirror_request_override(Callable())
	Session.set_source_request_override(Callable())
	get_window().size = _window_size


func _record_status(text: String) -> void:
	_statuses.append(text)


func _count_open() -> void:
	_opened += 1


func _seam(method: String, params: Dictionary) -> Variant:
	_requests.append({"method": method, "params": params})
	var reply: Variant = _replies.get(method, _err("E_TEST", "no reply scripted for %s" % method))
	if reply is Callable:
		return (reply as Callable).call(params)
	return reply


func _mirror_seam(method: String, _params: Dictionary) -> IpcEnvelope:
	_mirror.append(method)
	if method == "project.get":
		return _res(_project())
	if method == "run.list":
		return _res({"runs": []})
	return _err("E_TEST", "no mirror reply for %s" % method)


func _project() -> Dictionary:
	var design := _DESIGN.duplicate()
	design["alignment_id"] = "d-base" if _active == _BASE else "d-other"
	return {"project_id": "p-synthetic", "crs": "EPSG:5514", "name": "Synthetic project", "base_point": null, "path": null,
		"dirty": false, "alignments": [design]}


func _res(result: Dictionary) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.blobs = {}
	return envelope


func _err(code: String, message: String) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.error = {"code": code, "message": message}
	envelope.blobs = {}
	return envelope


func _asked(method: String) -> Array[Dictionary]:
	var found: Array[Dictionary] = []
	for request: Dictionary in _requests:
		if String(request["method"]) == method:
			found.append(request["params"])
	return found


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


## The synthetic project, opened in the mirror: its variants are listed through the seam, as after an open.
func _seed() -> void:
	Session.replace_project(_project(), PackedStringArray())
	await _settle()
	await _settle()
	_opened = 0


func _make_host(size: Vector2 = Vector2(900, 600)) -> Control:
	get_window().size = Vector2i(size)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.size = size
	add_child(host)
	auto_free(host)
	return host


func _make_shell() -> UiShell:
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600, 900)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


func _key(keycode: Key, pressed: bool = true) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = pressed
	return event


func _tap(keycode: Key) -> void:
	get_viewport().push_input(_key(keycode))
	get_viewport().push_input(_key(keycode, false))


## Waits until `done` is true, at most `frames` frames.
func _until(done: Callable, frames: int = 120) -> void:
	for _i in frames:
		if done.call():
			return
		await get_tree().process_frame


# --- the switcher --------------------------------------------------------------------------------------------------------

## Acceptance 4: the dropdown lists the variants in the backend's order, marks the preferred one and selects the active one.
func test_the_switcher_lists_the_variants_marks_the_preferred_and_selects_the_active() -> void:
	await _seed()
	var picker := VariantPicker.create()
	_make_host().add_child(picker)
	await _settle()
	var dropdown := picker.dropdown()
	assert_int(dropdown.item_count).is_equal(_variants.size())
	for index in _variants.size():
		assert_str(dropdown.get_item_text(index)).is_equal(VariantPicker.item_text(_variants[index]))
	assert_str(dropdown.get_item_text(0)).is_not_equal(String(_variants[0]["name"]))
	assert_str(dropdown.get_item_text(1)).is_equal(String(_variants[1]["name"]))
	assert_int(dropdown.selected).is_equal(0)
	assert_array(Array(picker.ids())).is_equal([_BASE, _OTHER])


## Acceptance 4: choosing a variant calls `variant.activate`, then reads the document views again as an open does (`project.get`,
## then the runs), without the open's project change, so the camera stays. The dropdown and the status bar then show the variant.
func test_choosing_a_variant_activates_it_and_reads_the_views_again_without_reopening() -> void:
	await _seed()
	var shell := await _make_shell()
	await _settle()
	var picker := VariantPicker.create()
	_make_host().add_child(picker)
	await _settle()
	_mirror.clear()
	picker.dropdown().select(1)
	picker.dropdown().item_selected.emit(1)
	await _until(func() -> bool: return not picker.is_switching())
	assert_array(_asked("variant.activate")).is_equal([{"id": _OTHER}])
	assert_array(_mirror).contains(["project.get", "run.list"])
	assert_int(_mirror.find("project.get")).is_less(_mirror.find("run.list"))
	assert_int(_opened).append_failure_message("the switch reopened the project").is_equal(0)
	assert_str(Session.active_variant_id()).is_equal(_OTHER)
	assert_str(String(Session.alignments()[0]["alignment_id"])).is_equal("d-other")
	assert_int(picker.dropdown().selected).is_equal(1)
	assert_str(shell.status_variant().text).contains("Option B")


## A refused switch keeps the active variant selected and puts the reason in the status bar.
func test_a_refused_switch_keeps_the_dropdown_and_says_why() -> void:
	await _seed()
	_replies["variant.activate"] = _err("E_BAD_PARAMS", "Synthetic refusal")
	var picker := VariantPicker.create()
	_make_host().add_child(picker)
	await _settle()
	_mirror.clear()
	picker.dropdown().select(1)
	picker.dropdown().item_selected.emit(1)
	await _until(func() -> bool: return not picker.is_switching())
	assert_int(picker.dropdown().selected).is_equal(0)
	assert_array(_mirror).is_empty()
	assert_str(_statuses[_statuses.size() - 1]).is_equal("Synthetic refusal")


## The switcher's minimum width does not depend on the variants' names: a long name is clipped, and its whole text is the tooltip.
func test_the_switcher_keeps_its_width_whatever_the_names() -> void:
	await _seed()
	var picker := VariantPicker.create()
	_make_host().add_child(picker)
	await _settle()
	var narrow := picker.get_combined_minimum_size().x
	_variants[1]["name"] = "A very long synthetic variant name that would not fit a ribbon at all"
	await Session.fetch_variants()
	await _settle()
	assert_float(picker.get_combined_minimum_size().x).is_equal(narrow)
	assert_float(picker.dropdown().get_combined_minimum_size().x).is_equal(VariantPicker.DROPDOWN_W)
	print("T-182 variant picker minimum width: %.0f px (dropdown %.0f px)" % [narrow, picker.dropdown().get_combined_minimum_size().x])


## T-207 A (F114): the dropdown clips a long name, so its tooltip is the whole text as the list shows it, the preferred mark included.
func test_the_switcher_tooltip_is_the_full_text_of_the_active_variant() -> void:
	await _seed()
	var picker := VariantPicker.create()
	_make_host().add_child(picker)
	await _settle()
	assert_str(picker.dropdown().tooltip_text).contains(VariantPicker.item_text(_variants[0]))
	assert_str(picker.dropdown().tooltip_text).contains("(preferred)")


# --- the status bar ------------------------------------------------------------------------------------------------------

## Acceptance 4: the status bar shows the active variant's name after the alignment; a click opens the Variants dialog.
func test_the_status_bar_shows_the_active_variant_after_the_alignment() -> void:
	await _seed()
	var shell := await _make_shell()
	await _settle()
	var label := shell.status_variant()
	assert_bool(label.visible).is_true()
	assert_str(label.text).contains(Session.active_variant_name())
	var segments := label.get_parent()
	var alignment_index := -1
	for child: Node in segments.get_children():
		if child is Label and (child as Label).text.contains("Synthetic design"):
			alignment_index = child.get_index()
	assert_int(alignment_index).is_greater_equal(0)
	assert_int(label.get_index()).is_greater(alignment_index)
	label.pressed.emit()
	await _settle()
	assert_bool(shell.variants_dialog().visible).is_true()
	shell.close_dialogs()


# --- the Variants dialog -------------------------------------------------------------------------------------------------

func _open_variants(shell: UiShell) -> VariantsDialog:
	shell.open_variants()
	await _settle()
	return shell.variants_dialog()


## Acceptance 4: the dialog lists each variant's name, note, parent, creation time and design-object count.
func test_the_variants_dialog_lists_name_note_parent_created_and_count() -> void:
	await _seed()
	var shell := await _make_shell()
	var dialog := await _open_variants(shell)
	var rows := dialog.rows()
	assert_int(rows.size()).is_equal(2)
	assert_str(String(rows[1]["name"])).is_equal("Option B")
	assert_str(String(rows[1]["note"])).is_equal("Lower gradient")
	assert_str(String(rows[1]["parent"])).is_equal("Base")
	assert_str(String(rows[1]["created"])).is_equal(Fmt.local_time("2026-12-02T10:30:00+00:00"))
	assert_str(String(rows[1]["objects"])).is_equal(Fmt.count(2))
	assert_str(dialog.selected_id()).is_equal(_BASE)
	shell.close_dialogs()


## Acceptance 4: New, Rename, Note and Make preferred are each one command on the selected variant.
func test_each_action_is_one_command_on_the_selected_variant() -> void:
	await _seed()
	for method: String in ["variant.create", "variant.rename", "variant.set_note", "variant.set_preferred"]:
		_replies[method] = _res({"id": "v-new" if method == "variant.create" else _OTHER})
	var shell := await _make_shell()
	var dialog := await _open_variants(shell)
	dialog.select_variant(_OTHER)
	dialog.button(&"new").pressed.emit()
	await _settle()
	assert_bool(dialog.prompt().visible).is_true()
	dialog.prompt().edit().text = "Option C"
	dialog.prompt().confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("variant.create")).is_equal([{"name": "Option C", "parent_id": _OTHER}])
	dialog.select_variant(_OTHER)
	dialog.button(&"rename").pressed.emit()
	dialog.prompt().edit().text = "Option B2"
	dialog.prompt().confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("variant.rename")).is_equal([{"id": _OTHER, "name": "Option B2"}])
	dialog.select_variant(_OTHER)
	dialog.button(&"note").pressed.emit()
	assert_str(dialog.prompt().edit().text).is_equal("Lower gradient")
	dialog.prompt().edit().text = "Steeper"
	dialog.prompt().confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("variant.set_note")).is_equal([{"id": _OTHER, "note": "Steeper"}])
	dialog.select_variant(_OTHER)
	dialog.button(&"prefer").pressed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("variant.set_preferred")).is_equal([{"id": _OTHER}])
	shell.close_dialogs()


## Acceptance 4: Delete asks first, naming the variant and the count of design objects that go with it; only the confirmation sends
## `variant.delete`, and Cancel sends nothing.
func test_delete_asks_first_with_the_design_object_count() -> void:
	await _seed()
	_replies["variant.delete"] = _res({"id": _OTHER, "removed_rows": 2})
	var shell := await _make_shell()
	var dialog := await _open_variants(shell)
	dialog.select_variant(_OTHER)
	dialog.button(&"delete").pressed.emit()
	await _settle()
	var confirm := dialog.delete_confirmation()
	assert_bool(confirm.visible).is_true()
	assert_str(confirm.dialog_text).is_equal(VariantsDialog.delete_question(_variants[1]))
	assert_str(confirm.dialog_text).contains("Option B")
	assert_str(confirm.dialog_text).contains(Fmt.count(2))
	assert_array(_asked("variant.delete")).is_empty()
	confirm.get_cancel_button().pressed.emit()
	await _settle()
	assert_array(_asked("variant.delete")).is_empty()
	dialog.button(&"delete").pressed.emit()
	await _settle()
	confirm.confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("variant.delete")).is_equal([{"id": _OTHER}])
	shell.close_dialogs()


## The preferred variant cannot be deleted from the dialog, and a refused command shows its sentence in the dialog.
func test_the_preferred_variant_cannot_be_deleted_and_a_refusal_shows_in_the_dialog() -> void:
	await _seed()
	_replies["variant.rename"] = _err("E_BAD_PARAMS", "Synthetic duplicate name")
	var shell := await _make_shell()
	var dialog := await _open_variants(shell)
	dialog.select_variant(_BASE)
	assert_bool(dialog.button(&"delete").disabled).is_true()
	dialog.button(&"rename").pressed.emit()
	dialog.prompt().edit().text = "Option B"
	dialog.prompt().confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_bool(dialog.problem_label().visible).is_true()
	assert_str(dialog.problem_label().text).is_equal("Synthetic duplicate name")
	shell.close_dialogs()


## Acceptance 5: Escape closes the Variants dialog and the focus returns where it came from.
func test_escape_closes_the_dialog_and_returns_the_focus() -> void:
	await _seed()
	var shell := await _make_shell()
	# A control outside the view: the shell itself gives the view the keys when nothing has them, so a start in the view
	# would pass without the dialog returning the focus.
	var start := shell.layers_panel().tree()
	start.grab_focus()
	await _settle()
	var dialog := await _open_variants(shell)
	assert_bool(dialog.visible).is_true()
	_tap(KEY_ESCAPE)
	await _settle()
	await _settle()
	assert_bool(dialog.visible).is_false()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(start)


# --- the Compare dialog --------------------------------------------------------------------------------------------------

func _compare_result() -> Dictionary:
	return {
		"a": _BASE, "b": _OTHER,
		"rows": [
			{"lineage": "l-1", "kind": "alignment_design", "state": "changed", "fields": ["data", "status"]},
			{"lineage": "l-2", "kind": "alignment_design", "state": "only_a", "fields": []},
			{"lineage": "l-3", "kind": "alignment_design", "state": "same", "fields": []},
		],
		"objects": [
			{"lineage": "l-1", "a_id": "d-base", "b_id": "d-other", "name": "Main line"},
			{"lineage": "l-2", "a_id": "d-gone", "b_id": null, "name": "Siding"},
			{"lineage": "l-3", "a_id": "d-same-a", "b_id": "d-same-b", "name": "Spur"},
		],
		"added": 0, "removed": 1, "changed": 1, "same": 1,
	}


## Acceptance 4: the counts at the top are the backend's; each row names the object, its kind, the change and the changed fields;
## the filter shows one kind of change.
func test_compare_shows_the_counts_the_rows_and_filters_by_change() -> void:
	await _seed()
	_replies["variant.compare"] = _res(_compare_result())
	var shell := await _make_shell()
	var dialog := await _open_variants(shell)
	dialog.select_variant(_BASE)
	dialog.button(&"compare").pressed.emit()
	var compare := shell.compare_dialog()
	await _until(func() -> bool: return not compare.is_loading())
	assert_bool(compare.visible).is_true()
	assert_array(_asked("variant.compare")).is_equal([{"a": _BASE, "b": _OTHER}])
	var tally := CompareDialog.counts(_compare_result())
	for state: String in tally:
		assert_str(compare.counts_label().text).contains(Fmt.count(int(tally[state])))
	assert_str(compare.counts_label().text).is_equal(tr("Added %s · Removed %s · Changed %s · The same %s") % ["0", "1", "1", "1"])
	var rows := compare.shown_rows()
	assert_int(rows.size()).is_equal(3)
	assert_str(String(rows[0]["object"])).is_equal("Main line")
	assert_str(String(rows[0]["kind"])).is_equal(CompareDialog.kind_text("alignment_design"))
	assert_str(String(rows[0]["change"])).is_equal(CompareDialog.filter_text("changed"))
	assert_str(String(rows[0]["fields"])).is_equal("%s, %s" % [CompareDialog.field_text("data"), CompareDialog.field_text("status")])
	compare.filter().select(CompareDialog.FILTERS.find("only_a"))
	compare.filter().item_selected.emit(CompareDialog.FILTERS.find("only_a"))
	await _settle()
	rows = compare.shown_rows()
	assert_int(rows.size()).is_equal(1)
	assert_str(String(rows[0]["object"])).is_equal("Siding")
	shell.close_dialogs()


## Acceptance 4: Enter on a row activates the variant that holds the object, then selects the object and flies to it; a removed
## object is in the first variant.
func test_enter_on_a_compare_row_activates_the_variant_selects_the_object_and_flies() -> void:
	await _seed()
	_replies["variant.compare"] = _res(_compare_result())
	var shell := await _make_shell()
	shell.open_compare(_BASE, _OTHER)
	var compare := shell.compare_dialog()
	await _until(func() -> bool: return not compare.is_loading())
	var flown: Array[String] = []
	compare.fly_to_requested.connect(func(object_id: String) -> void: flown.append(object_id))
	var selected_when_activated: Array = []
	_replies["variant.activate"] = func(params: Dictionary) -> IpcEnvelope:
		selected_when_activated.append(Session.selection().id())
		_active = String(params["id"])
		return _res({"id": _active})
	compare.tree().grab_focus()
	compare.tree().get_root().get_child(0).select(0)
	await _settle()
	_tap(KEY_ENTER)
	await _until(func() -> bool: return not compare.is_activating() and not flown.is_empty())
	assert_array(_asked("variant.activate")).is_equal([{"id": _OTHER}])
	assert_array(selected_when_activated).is_equal([""])
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_ALIGNMENT))
	assert_str(Session.selection().id()).is_equal("d-other")
	assert_array(flown).is_equal(["d-other"])
	assert_dict(CompareDialog.target_of(CompareDialog.joined_rows(_compare_result())[1], _BASE, _OTHER)).is_equal(
		{"variant": _BASE, "object": "d-gone"})
	shell.close_dialogs()


## T-206: a changed row with a span shows the span in its stations of the second variant, and going to it leaves the framed span
## for the shell to frame; a row without one frames nothing.
func test_a_changed_row_shows_its_span_and_going_to_it_frames_that_span() -> void:
	await _seed()
	var result := _compare_result()
	var span := {"alignment_id": "d-other", "before_start": 16000.0, "before_end": 16400.0,
		"after_start": 16010.0, "after_end": 16410.0, "delta": 10.0}
	(result["objects"] as Array)[0]["span"] = span
	_replies["variant.compare"] = _res(result)
	_replies["variant.activate"] = _res({"id": _OTHER})
	var shell := await _make_shell()
	shell.open_compare(_BASE, _OTHER)
	var compare := shell.compare_dialog()
	await _until(func() -> bool: return not compare.is_loading())
	assert_str(String(compare.shown_rows()[0]["fields"])).contains(CompareDialog.span_text(span))
	assert_str(CompareDialog.span_text(span)).is_equal(tr("%s – %s") % [Fmt.station(16010.0), Fmt.station(16410.0)])
	assert_dict(compare.framed_span()).is_empty()
	await compare.activate_row(CompareDialog.joined_rows(result)[0])
	assert_float(float(compare.framed_span()["after_start"])).is_equal(16010.0)
	assert_float(float(compare.framed_span()["after_end"])).is_equal(16410.0)
	await compare.activate_row(CompareDialog.joined_rows(result)[2])
	assert_dict(compare.framed_span()).is_empty()
	shell.close_dialogs()


## A refused activation selects nothing and flies nowhere.
func test_a_refused_activation_from_compare_selects_nothing() -> void:
	await _seed()
	_replies["variant.compare"] = _res(_compare_result())
	_replies["variant.activate"] = _err("E_BAD_PARAMS", "Synthetic refusal")
	var shell := await _make_shell()
	shell.open_compare(_BASE, _OTHER)
	var compare := shell.compare_dialog()
	await _until(func() -> bool: return not compare.is_loading())
	var flown: Array[String] = []
	compare.fly_to_requested.connect(func(object_id: String) -> void: flown.append(object_id))
	await compare.activate_row(CompareDialog.joined_rows(_compare_result())[0])
	assert_str(Session.selection().id()).is_empty()
	assert_array(flown).is_empty()
	assert_bool(compare.get_node("Margin/Column/Problem").visible).is_true()
	shell.close_dialogs()


## T-264 contract 6: a long note shows on one line in its cell, cut with an ellipsis, and its tooltip holds the whole note, wrapped.
func test_a_long_notes_tooltip_holds_the_whole_note() -> void:
	var long_note := "Lower gradient through the cutting, with the bridge over the river raised by half a metre so the flood level " \
		+ "of the last survey clears the deck.\nAsk the drainage team."
	_variants[1]["note"] = long_note
	await _seed()
	var shell := await _make_shell()
	var dialog := await _open_variants(shell)
	var item := dialog.tree().get_root().get_child(1)
	var tip := item.get_tooltip_text(VariantsDialog.COLUMN_NOTE)
	assert_str(tip.replace("\n", " ")).is_equal(long_note.replace("\n", " "))
	for line: String in tip.split("\n"):
		assert_int(line.length()).append_failure_message(line).is_less_equal(VariantsDialog.NOTE_TIP_CHARS)
	assert_str(item.get_text(VariantsDialog.COLUMN_NOTE)).is_equal(long_note.replace("\n", " "))
	assert_int(item.get_text_overrun_behavior(VariantsDialog.COLUMN_NOTE)).is_equal(TextServer.OVERRUN_TRIM_ELLIPSIS)
	assert_str(VariantsDialog.note_tooltip("Short")).is_equal("Short")
	assert_str(VariantsDialog.note_tooltip("")).is_empty()
	shell.close_dialogs()
