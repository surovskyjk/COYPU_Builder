extends GdUnitTestSuite
## Live backend test of the history list and the variants (T-182). The real backend and a UiShell mounted as the shell unit tests mount
## it; the project is a synthetic one saved under user:// (outside the repository) and opened again, so it holds its first variant.
## The History tab lists what `history.list` lists and goes to an entry with one `history.goto`; the variant switcher activates a
## variant and the views read it; the Compare dialog activates the variant that holds an object and selects it; the Inspector's
## Status is one command that Ctrl+Z, outside a text field, undoes.
##
## Tests run in declaration order and share the backend. Each one opens its own project.

var _READY_TIMEOUT_SEC := IpcProcessSupervisor.startup_timeout_sec()
const _REPLY_TIMEOUT_SEC := 90.0
const _POLL_STEP_SEC := 0.05
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _FILE_PROJECT := "user://coypu_history_variants_live.coypub"
## A feasible design: one curve between two straights, on a constant grade (the backend tests' synthetic design).
const _DESIGN := {
	"name": "Synthetic design",
	"pis": [
		{"e": 0.0, "n": 0.0},
		{"e": 0.0, "n": 1000.0, "radius": 300.0, "entry": {"kind": "clothoid", "length": 60.0},
			"exit": {"kind": "clothoid", "length": 60.0}},
		{"e": 800.0, "n": 1000.0},
	],
	"vpis": [{"station": 0.0, "height": 200.0}, {"station": 1500.0, "height": 203.0}],
}
const _EDITS := 3


func before() -> void:
	Backend.start()
	await _await_state(Backend.State.READY, _READY_TIMEOUT_SEC)


func after() -> void:
	Backend.shutdown()
	DirAccess.remove_absolute(ProjectSettings.globalize_path(_FILE_PROJECT))


func after_test() -> void:
	Session.selection().clear()


## Acceptance 3: the History tab shows what `history.list` lists, and a row goes there in one `history.goto`: the design is then as
## it was after that entry, and the tab follows the one `document.changed`.
func test_the_history_tab_lists_the_journal_and_goes_to_an_entry() -> void:
	if not _require_ready():
		return
	var shell := await _mount_shell()
	var design_id := await _open_project_with_design()
	assert_str(design_id).is_not_empty()
	var first_end := await _end_pi(design_id)
	for step in _EDITS:
		await _move_end(design_id, 10.0)
	shell.select_bottom_tab(UiShell.BOTTOM_TAB_HISTORY)
	var panel := shell.history_panel()
	var listed := await Backend.request("history.list", {})
	assert_str(listed.type).is_equal("res")
	var total := int(listed.result["total"])
	assert_bool(await _wait_until(func() -> bool: return panel.rows().size() == total + 1 and panel.cursor() == total,
		_REPLY_TIMEOUT_SEC)).append_failure_message("the History tab did not list the journal").is_true()
	var entries: Array = listed.result["entries"]
	for index in entries.size():
		assert_int(int(panel.rows()[index + 1]["seq"])).is_equal(int(entries[index]["seq"]))
		assert_str(String(panel.rows()[index + 1]["text"])).is_equal(String(entries[index]["label"]))
	var create_seq := total - _EDITS
	var changes := [0]
	var count_change := func(_change: Dictionary) -> void: changes[0] += 1
	Backend.document_changed.connect(count_change)
	await panel.go_to(create_seq)
	assert_bool(await _wait_until(func() -> bool: return panel.cursor() == create_seq, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("the History tab did not follow the go-to").is_true()
	await get_tree().create_timer(0.3).timeout
	Backend.document_changed.disconnect(count_change)
	assert_int(changes[0]).append_failure_message("a go-to across %d entries sent more than one document.changed" % _EDITS).is_equal(1)
	assert_dict(await _end_pi(design_id)).is_equal(first_end)
	for row: Dictionary in panel.rows():
		assert_bool(bool(row["dimmed"])).is_equal(int(row["seq"]) > create_seq)
	await panel.go_to(total)
	assert_bool(await _wait_until(func() -> bool: return panel.cursor() == total, _REPLY_TIMEOUT_SEC)).is_true()


## Acceptance 4: the switcher activates a variant and the views read its designs; the Compare dialog's Enter activates the variant that
## holds the object, selects it and flies to it.
func test_the_switcher_and_compare_activate_the_variant_that_holds_the_object() -> void:
	if not _require_ready():
		return
	var shell := await _mount_shell()
	var design_id := await _open_project_with_design()
	assert_str(design_id).is_not_empty()
	assert_bool(await _wait_until(func() -> bool: return Session.variants().size() == 1, _REPLY_TIMEOUT_SEC)).is_true()
	var base := Session.active_variant_id()
	var created := await Session.variant_command("variant.create", {"name": "Option B", "parent_id": base})
	assert_str(created.type).is_equal("res")
	var other := String(created.result["id"])
	var picker := VariantPicker.create()
	shell.add_child(picker)
	auto_free(picker)
	await _settle()
	assert_int(picker.dropdown().item_count).is_equal(2)
	var index := Array(picker.ids()).find(other)
	picker.dropdown().select(index)
	picker.dropdown().item_selected.emit(index)
	assert_bool(await _wait_until(func() -> bool: return not picker.is_switching() and Session.active_variant_id() == other,
		_REPLY_TIMEOUT_SEC)).is_true()
	assert_bool(await _wait_until(func() -> bool: return _design_ids().size() == 1 and _design_ids()[0] != design_id,
		_REPLY_TIMEOUT_SEC)).append_failure_message("the views did not read the variant's design").is_true()
	var copy_id: String = _design_ids()[0]
	await _move_end(copy_id, 25.0)
	assert_str((await Session.activate_variant(base)).type).is_equal("res")
	assert_bool(await _wait_until(func() -> bool: return _design_ids() == [design_id], _REPLY_TIMEOUT_SEC)).is_true()

	var compare := shell.compare_dialog()
	shell.open_compare(base, other)
	assert_bool(await _wait_until(func() -> bool: return not compare.is_loading() and compare.shown_rows().size() == 1,
		_REPLY_TIMEOUT_SEC)).is_true()
	assert_str(String(compare.shown_rows()[0]["change"])).is_equal(CompareDialog.filter_text(CompareDialog.STATE_CHANGED))
	assert_str(String(compare.shown_rows()[0]["object"])).is_equal(String(_DESIGN["name"]))
	var flown: Array[String] = []
	compare.fly_to_requested.connect(func(object_id: String) -> void: flown.append(object_id))
	compare.tree().get_root().get_child(0).select(0)
	compare.tree().item_activated.emit()
	assert_bool(await _wait_until(func() -> bool: return not flown.is_empty(), _REPLY_TIMEOUT_SEC)).is_true()
	assert_str(Session.active_variant_id()).is_equal(other)
	assert_str(Session.selection().id()).is_equal(copy_id)
	assert_array(flown).is_equal([copy_id])
	shell.close_dialogs()


## Acceptance 4 and 5: the Inspector's Status is one command; Ctrl+Z with the view focused undoes it and the Inspector shows it.
func test_the_inspector_status_is_one_command_that_ctrl_z_undoes() -> void:
	if not _require_ready():
		return
	var shell := await _mount_shell()
	var design_id := await _open_project_with_design()
	assert_str(design_id).is_not_empty()
	assert_bool(await _wait_until(func() -> bool: return _design_ids() == [design_id], _REPLY_TIMEOUT_SEC)).is_true()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, design_id)
	var sections := shell.inspector_panel().design_sections()
	var loaded := func() -> bool: return sections.is_visible_in_tree() and not sections.is_loading() and not sections.object().is_empty()
	assert_bool(await _wait_until(loaded, _REPLY_TIMEOUT_SEC)).is_true()
	var stored := String(sections.object()["status"])
	var target := "to_be_removed" if stored != "to_be_removed" else "existing"
	var before := int((await Backend.request("history.list", {})).result["total"])
	var picker := sections.status_picker()
	picker.select(DesignSections.STATUSES.find(target))
	picker.item_selected.emit(DesignSections.STATUSES.find(target))
	assert_bool(await _wait_until(func() -> bool: return not sections.is_pending(), _REPLY_TIMEOUT_SEC)).is_true()
	var got := await Backend.request("entity.get", {"id": design_id})
	assert_str(String(got.result["status"])).is_equal(target)
	assert_int(int((await Backend.request("history.list", {})).result["total"])).is_equal(before + 1)
	shell.focus_regions().focus(&"view")
	await _settle()
	Input.parse_input_event(_ctrl(KEY_Z))
	Input.parse_input_event(_ctrl(KEY_Z, false))
	assert_bool(await _wait_until(func() -> bool: return String(sections.object().get("status", "")) == stored, _REPLY_TIMEOUT_SEC)) \
		.append_failure_message("Ctrl+Z did not undo the status, or the Inspector did not show it").is_true()
	assert_int(picker.selected).is_equal(DesignSections.STATUSES.find(stored))


## The shell as the shell unit tests mount it: a host the size of the app, with the shell in it.
func _mount_shell() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	get_tree().root.add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await _settle()
	return shell


## Coroutine: a new project, saved and opened again (so its first variant is listed), with one design created in it. Returns the
## design's id, or "" after a failure.
func _open_project_with_design() -> String:
	var project := await Backend.request("project.new", {"crs": "EPSG:5514"})
	if project.type != "res":
		fail("project.new failed: %s" % str(project.error))
		return ""
	var saved := await Backend.request("project.save", {"path": _global(_FILE_PROJECT)})
	if saved.type != "res":
		fail("project.save failed: %s" % str(saved.error))
		return ""
	var opened := await Backend.request("project.open", {"path": _global(_FILE_PROJECT)})
	if opened.type != "res":
		fail("project.open failed: %s" % str(opened.error))
		return ""
	var created := await Backend.request("design.create", _DESIGN)
	if created.type != "res":
		fail("design.create failed: %s" % str(created.error))
		return ""
	var state := await Backend.request("project.get", {})
	if state.type == "res":
		Session.set_project_info(state.result)
	await _settle()
	return String(created.result["design_id"])


func _end_pi(design_id: String) -> Dictionary:
	var design := await Backend.request("design.get", {"design_id": design_id})
	var pis: Array = design.result["pis"]
	return {"e": pis[-1]["e"], "n": pis[-1]["n"]}


func _move_end(design_id: String, by: float) -> void:
	var design := await Backend.request("design.get", {"design_id": design_id})
	var pis: Array = design.result["pis"]
	var edit := {"kind": "move_pi", "index": pis.size() - 1, "e": float(pis[-1]["e"]) + by, "n": float(pis[-1]["n"])}
	var edited := await Backend.request("design.edit", {"design_id": design_id, "edit": edit})
	assert_str(edited.type).append_failure_message("design.edit failed: %s" % str(edited.error)).is_equal("res")


## The ids of the designs the session's mirror lists.
func _design_ids() -> Array:
	var ids := []
	for alignment: Dictionary in Session.alignments():
		if bool(alignment.get("design", false)):
			ids.append(String(alignment["alignment_id"]))
	return ids


func _ctrl(keycode: Key, pressed: bool = true) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.ctrl_pressed = true
	event.pressed = pressed
	return event


func _settle() -> void:
	await get_tree().process_frame
	await get_tree().process_frame


func _wait_until(predicate: Callable, timeout_sec: float) -> bool:
	var started := Time.get_ticks_msec()
	while not predicate.call():
		if Time.get_ticks_msec() - started > timeout_sec * 1000.0:
			return false
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
	return true


func _require_ready() -> bool:
	if Backend.state() != Backend.State.READY:
		fail("backend never reached READY")
		return false
	return true


func _await_state(target: Backend.State, timeout_sec: float) -> bool:
	var elapsed := 0.0
	while Backend.state() != target and elapsed < timeout_sec:
		await get_tree().create_timer(_POLL_STEP_SEC).timeout
		elapsed += _POLL_STEP_SEC
	return Backend.state() == target


static func _global(path: String) -> String:
	return ProjectSettings.globalize_path(path)
