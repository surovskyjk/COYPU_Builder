extends GdUnitTestSuite
## The Inspector's sections for a design object (T-182): the Status dropdown, the Stage dropdown with "No stage" and the "Stages…"
## button, the Properties form built from `entity.props_schema` (text, a number with its unit, a choice, yes/no) committing on Enter
## or on leaving the field, a refused value put back with its reason beside the field, Escape putting the stored value back, and no
## sections for a context object or an imported alignment. Also the Stages dialog: create, rename, reorder and delete, with the stage
## that receives the objects. The requests go through a scripted seam ([method Session.set_design_request_override]).

const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
const _THEME := "res://addons/coypu_shell/ui/theme/engineering_theme.tres"
const _DESIGN_ID := "d-1"
const _DESIGN := {"alignment_id": _DESIGN_ID, "name": "Synthetic design", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 900.0, "length": 900.0, "warnings": [], "profile_idealised": false, "design": true}
const _IMPORTED := {"alignment_id": "al-1", "name": "Synthetic line", "mode": "heavy_rail", "station_start": 0.0,
	"station_end": 500.0, "length": 500.0, "warnings": [], "profile_idealised": false}

var _replies: Dictionary = {}
var _requests: Array[Dictionary] = []
var _object: Dictionary = {}
var _stages: Array = []
var _window_size := Vector2i.ZERO


func before_test() -> void:
	_requests = []
	_window_size = get_window().size
	_object = {"id": _DESIGN_ID, "kind": "alignment_design", "variant_id": "v-1", "lineage": "l-1", "status": "new",
		"stage_id": "s-2", "props": {"classification": {"code": "R-12"}, "user": {"width_m": 2.5, "fenced": true}}}
	_stages = [
		{"id": "s-1", "name": "Preparation", "order": 0, "planned_start": null, "planned_end": null, "note": "", "objects": 0},
		{"id": "s-2", "name": "Track works", "order": 1, "planned_start": null, "planned_end": null, "note": "", "objects": 1},
		{"id": "s-3", "name": "Finishing", "order": 2, "planned_start": null, "planned_end": null, "note": "", "objects": 0},
	]
	_replies = {
		"entity.get": func(_params: Dictionary) -> IpcEnvelope: return _res(_object.duplicate(true)),
		"entity.props_schema": _res(_schema()),
		"stage.list": func(_params: Dictionary) -> IpcEnvelope: return _res({"stages": _stages.duplicate(true)}),
		"entity.set_status": func(params: Dictionary) -> IpcEnvelope:
			_object["status"] = params["status"]
			return _res({"ids": params["ids"]}),
		"entity.set_stage": func(params: Dictionary) -> IpcEnvelope:
			_object["stage_id"] = params["stage_id"]
			return _res({"ids": params["ids"]}),
		"entity.set_props": func(params: Dictionary) -> IpcEnvelope:
			_object["props"] = params["props"]
			return _res({"id": params["id"], "props": params["props"]}),
		"variant.list": _res({"active": "v-1", "variants": []}),
	}
	Session.set_design_request_override(_seam)
	Session.replace_project({"project_id": "p-synthetic", "crs": "EPSG:5514", "name": "Synthetic project", "base_point": null,
		"path": null, "dirty": false, "alignments": [_DESIGN, _IMPORTED]}, PackedStringArray())


func after_test() -> void:
	Session.selection().clear()
	Session.replace_project({"project_id": "", "crs": null, "base_point": null, "alignments": []}, PackedStringArray())
	await _settle()
	Session.set_design_request_override(Callable())
	get_window().size = _window_size


func _schema() -> Dictionary:
	return {"kind": "alignment_design", "user_max": 200, "text_max": 500, "key_pattern": "^[A-Za-z]",
		"sets": [
			{"name": "classification", "fields": ["code", "system"], "free": false},
			{"name": "material", "fields": ["name"], "free": false,
				"specs": {"name": {"type": "choice", "choices": ["Concrete", "Steel"]}}},
			{"name": "user", "fields": [], "free": true},
		]}


func _seam(method: String, params: Dictionary) -> Variant:
	_requests.append({"method": method, "params": params})
	var reply: Variant = _replies.get(method, _err("E_TEST", "no reply scripted for %s" % method))
	if reply is Callable:
		return (reply as Callable).call(params)
	return reply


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


func _until(done: Callable, frames: int = 120) -> void:
	for _i in frames:
		if done.call():
			return
		await get_tree().process_frame


func _make_panel() -> InspectorPanel:
	get_window().size = Vector2i(360, 1000)
	var host := Control.new()
	host.theme = load(_THEME) as Theme
	host.size = Vector2(360, 1000)
	add_child(host)
	auto_free(host)
	var panel := InspectorPanel.new()
	panel.size = Vector2(360, 1000)
	host.add_child(panel)
	await _settle()
	return panel


## The panel showing the design, its sections loaded.
func _design_panel() -> InspectorPanel:
	var panel := await _make_panel()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _DESIGN_ID)
	await _settle()
	await _until(func() -> bool: return panel.design_sections().is_visible_in_tree() and not panel.design_sections().is_loading())
	await _settle()
	panel.set_details_open(true)  # T-350: the properties are under "More properties"
	await _settle()
	return panel


func _key(keycode: Key, pressed: bool = true) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = pressed
	return event


func _tap(keycode: Key) -> void:
	get_viewport().push_input(_key(keycode))
	get_viewport().push_input(_key(keycode, false))


func _type(edit: LineEdit, text: String) -> void:
	edit.grab_focus()
	edit.select_all()
	edit.delete_text(0, edit.text.length())
	edit.insert_text_at_caret(text)
	edit.text_changed.emit(edit.text)


# --- which subjects have the sections ------------------------------------------------------------------------------------

## Acceptance 4: a design shows the sections and reads its columns; an imported alignment and a context object show none.
func test_a_design_shows_the_sections_and_an_imported_alignment_or_a_context_object_none() -> void:
	var panel := await _design_panel()
	var sections := panel.design_sections()
	assert_bool(sections.is_visible_in_tree()).is_true()
	assert_str(sections.object_id()).is_equal(_DESIGN_ID)
	assert_array(_asked("entity.get")).is_equal([{"id": _DESIGN_ID}])
	assert_array(_asked("entity.props_schema")).is_equal([{"kind": "alignment_design"}])
	Session.selection().select(SelectionState.KIND_ALIGNMENT, "al-1")
	await _settle()
	assert_bool(sections.is_visible_in_tree()).append_failure_message("an imported alignment showed the sections").is_false()
	assert_bool(sections.is_inside_tree()).append_failure_message("the sections were kept outside the tree").is_true()
	Session.select_context_object({"id": "ctx-1", "kind": "buildings", "source_id": "s-1"})
	await _settle()
	assert_str(String(panel.subject())).is_equal(String(InspectorPanel.SUBJECT_CONTEXT))
	assert_bool(sections.is_visible_in_tree()).append_failure_message("a context object showed the sections").is_false()
	var gets := _asked("entity.get").size()
	assert_int(gets).is_equal(1)


# --- status and stage ----------------------------------------------------------------------------------------------------

## Acceptance 4: the Status dropdown offers the four statuses, selects the stored one, and a choice sends `entity.set_status`.
func test_the_status_dropdown_sends_entity_set_status() -> void:
	var panel := await _design_panel()
	var status := panel.design_sections().status_picker()
	assert_int(status.item_count).is_equal(4)
	for index in DesignSections.STATUSES.size():
		assert_str(status.get_item_text(index)).is_equal(String(DesignSections.status_names()[DesignSections.STATUSES[index]]))
	assert_int(status.selected).is_equal(DesignSections.STATUSES.find("new"))
	var modified := DesignSections.STATUSES.find("modified")
	status.select(modified)
	status.item_selected.emit(modified)
	await _until(func() -> bool: return not panel.design_sections().is_pending())
	assert_array(_asked("entity.set_status")).is_equal([{"ids": [_DESIGN_ID], "status": "modified"}])
	assert_int(status.selected).is_equal(modified)


## A refused status goes back to the stored one, with the reason beside the dropdown.
func test_a_refused_status_is_put_back_with_its_reason() -> void:
	_replies["entity.set_status"] = _err("E_BAD_PARAMS", "Synthetic status refusal")
	var panel := await _design_panel()
	var status := panel.design_sections().status_picker()
	status.select(0)
	status.item_selected.emit(0)
	await _until(func() -> bool: return not panel.design_sections().is_pending())
	assert_int(status.selected).is_equal(DesignSections.STATUSES.find("new"))
	assert_bool(panel.design_sections().status_error().visible).is_true()
	assert_str(panel.design_sections().status_error().text).is_equal("Synthetic status refusal")


## Acceptance 4: the Stage dropdown lists the stages in order and "No stage"; a choice sends `entity.set_stage`, "No stage" null.
func test_the_stage_dropdown_lists_the_stages_in_order_and_no_stage() -> void:
	var panel := await _design_panel()
	var stage := panel.design_sections().stage_picker()
	assert_int(stage.item_count).is_equal(_stages.size() + 1)
	for index in _stages.size():
		assert_str(stage.get_item_text(index)).is_equal(String(_stages[index]["name"]))
	assert_str(stage.get_item_text(_stages.size())).is_equal(tr("No stage"))
	assert_int(stage.selected).is_equal(1)
	stage.select(2)
	stage.item_selected.emit(2)
	await _until(func() -> bool: return not panel.design_sections().is_pending())
	stage.select(_stages.size())
	stage.item_selected.emit(_stages.size())
	await _until(func() -> bool: return not panel.design_sections().is_pending())
	assert_array(_asked("entity.set_stage")).is_equal([{"ids": [_DESIGN_ID], "stage_id": "s-3"}, {"ids": [_DESIGN_ID], "stage_id": null}])


## Acceptance 4: "Stages…" opens the Stages dialog in the shell.
func test_the_stages_button_opens_the_stages_dialog() -> void:
	var shell := await _make_shell()
	Session.selection().select(SelectionState.KIND_ALIGNMENT, _DESIGN_ID)
	await _settle()
	var panel := shell.find_children("InspectorPanel", "InspectorPanel", true, false)[0] as InspectorPanel
	var sections := panel.design_sections()
	await _until(func() -> bool: return sections.is_visible_in_tree() and not sections.is_loading())
	sections.stages_button().pressed.emit()
	await _settle()
	assert_bool(shell.stages_dialog().visible).is_true()
	shell.close_dialogs()


# --- properties ----------------------------------------------------------------------------------------------------------

## Acceptance 4: the form follows the schema: a declared key is text, a stored number is a number field with its unit, a stored
## yes/no a check box, and a key with choices a dropdown. The stored values fill them.
func test_the_properties_form_follows_the_schema_and_the_stored_values() -> void:
	var panel := await _design_panel()
	var sections := panel.design_sections()
	assert_object(sections.prop_field("classification", "code")).is_instanceof(LineEdit)
	assert_str((sections.prop_field("classification", "code") as LineEdit).text).is_equal("R-12")
	assert_str((sections.prop_field("classification", "system") as LineEdit).text).is_empty()
	var width := sections.prop_field("user", "width_m")
	assert_object(width).is_instanceof(NumberField)
	assert_str((width as NumberField).text).is_equal("2.5")
	assert_str((width.get_parent().get_node("Unit") as Label).text).is_equal("m")
	assert_object(sections.prop_field("user", "fenced")).is_instanceof(CheckBox)
	assert_bool((sections.prop_field("user", "fenced") as CheckBox).button_pressed).is_true()
	var material := sections.prop_field("material", "name") as OptionButton
	assert_object(material).is_not_null()
	assert_int(material.item_count).is_equal(3)
	assert_int(material.selected).is_equal(0)


## Acceptance 4: Enter commits a text field with `entity.set_props`, the whole sets with the one value changed.
func test_enter_commits_a_text_property_with_the_whole_sets() -> void:
	var panel := await _design_panel()
	var code := panel.design_sections().prop_field("classification", "code") as LineEdit
	_type(code, "R-14")
	_tap(KEY_ENTER)
	await _until(func() -> bool: return not panel.design_sections().is_pending())
	assert_array(_asked("entity.set_props")).is_equal([{"id": _DESIGN_ID, "props": {
		"classification": {"code": "R-14"}, "user": {"width_m": 2.5, "fenced": true}}}])
	assert_str(code.text).is_equal("R-14")


## Acceptance 4: leaving a number field commits it; a check box and a choice commit at once; an unchanged field sends nothing.
func test_leaving_a_number_field_commits_and_a_check_box_and_a_choice_commit_at_once() -> void:
	var panel := await _design_panel()
	var sections := panel.design_sections()
	var width := sections.prop_field("user", "width_m") as NumberField
	width.grab_focus()
	await _settle()
	width.release_focus()
	await _settle()
	assert_array(_asked("entity.set_props")).append_failure_message("an unchanged field was sent").is_empty()
	_type(width, "3.25")
	width.release_focus()
	await _until(func() -> bool: return not sections.is_pending())
	assert_float(float(((_asked("entity.set_props")[0]["props"] as Dictionary)["user"] as Dictionary)["width_m"])).is_equal(3.25)
	var fenced := sections.prop_field("user", "fenced") as CheckBox
	fenced.button_pressed = false
	await _until(func() -> bool: return not sections.is_pending())
	assert_bool(bool(((_asked("entity.set_props")[1]["props"] as Dictionary)["user"] as Dictionary)["fenced"])).is_false()
	var material := sections.prop_field("material", "name") as OptionButton
	material.select(2)
	material.item_selected.emit(2)
	await _until(func() -> bool: return not sections.is_pending())
	assert_dict((_asked("entity.set_props")[2]["props"] as Dictionary)["material"]).is_equal({"name": "Steel"})


## Acceptance 4 (mutant "the form keeps a refused value"): a refused value is put back to the stored one, and the refusal shows
## beside the field.
func test_a_refused_property_is_put_back_and_the_refusal_shows_beside_the_field() -> void:
	_replies["entity.set_props"] = _err("E_BAD_PARAMS", "Synthetic property refusal")
	var panel := await _design_panel()
	var sections := panel.design_sections()
	var code := sections.prop_field("classification", "code") as LineEdit
	_type(code, "refused value")
	_tap(KEY_ENTER)
	await _until(func() -> bool: return not sections.is_pending())
	assert_int(_asked("entity.set_props").size()).is_equal(1)
	assert_str(code.text).is_equal("R-12")
	var error := sections.prop_error("classification", "code")
	assert_bool(error.visible).is_true()
	assert_str(error.text).is_equal("Synthetic property refusal")
	assert_object(error.get_parent()).is_same(code.get_parent().get_parent())


## Text that is not a number is refused before it is sent, and the stored number comes back.
func test_a_number_field_refuses_text_before_sending() -> void:
	var panel := await _design_panel()
	var sections := panel.design_sections()
	var width := sections.prop_field("user", "width_m") as NumberField
	_type(width, "wide")
	_tap(KEY_ENTER)
	await _settle()
	assert_array(_asked("entity.set_props")).is_empty()
	assert_str(width.text).is_equal("2.5")
	assert_bool(sections.prop_error("user", "width_m").visible).is_true()


## Escape abandons the edit: the stored value comes back and nothing is sent.
func test_escape_puts_the_stored_property_back_and_sends_nothing() -> void:
	var panel := await _design_panel()
	var code := panel.design_sections().prop_field("classification", "code") as LineEdit
	_type(code, "abandoned")
	_tap(KEY_ESCAPE)
	await _settle()
	assert_str(code.text).is_equal("R-12")
	assert_array(_asked("entity.set_props")).is_empty()


## The panel's rebuild waits while a property field has the focus, so a typed value is not lost to an unrelated change.
func test_a_rebuild_waits_while_a_property_field_is_edited() -> void:
	var panel := await _design_panel()
	var code := panel.design_sections().prop_field("classification", "code") as LineEdit
	_type(code, "typing")
	EventBus.alignments_changed.emit()
	await _settle()
	assert_bool(code.has_focus()).is_true()
	assert_str(code.text).is_equal("typing")


# --- the Stages dialog ---------------------------------------------------------------------------------------------------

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


func _open_stages(shell: UiShell) -> StagesDialog:
	shell.open_stages()
	var dialog := shell.stages_dialog()
	await _until(func() -> bool: return dialog.stages().size() == _stages.size())
	return dialog


## Acceptance 4: the Stages dialog creates, renames and reorders, each one command.
func test_the_stages_dialog_creates_renames_and_reorders() -> void:
	_replies["stage.create"] = _res({"id": "s-4"})
	_replies["stage.update"] = _res({"id": "s-2"})
	_replies["stage.reorder"] = _res({})
	var shell := await _make_shell()
	var dialog := await _open_stages(shell)
	assert_int(dialog.tree().get_root().get_child_count()).is_equal(3)
	dialog.button(&"new").pressed.emit()
	dialog.prompt().edit().text = "Handover"
	dialog.prompt().confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("stage.create")).is_equal([{"name": "Handover"}])
	dialog.select_stage("s-2")
	dialog.button(&"rename").pressed.emit()
	assert_str(dialog.prompt().edit().text).is_equal("Track works")
	dialog.prompt().edit().text = "Track and catenary"
	dialog.prompt().confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("stage.update")).is_equal([{"id": "s-2", "name": "Track and catenary"}])
	dialog.select_stage("s-2")
	dialog.button(&"up").pressed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("stage.reorder")).is_equal([{"ids": ["s-2", "s-1", "s-3"]}])
	dialog.select_stage("s-1")
	assert_bool(dialog.button(&"up").disabled).is_true()
	shell.close_dialogs()


## Acceptance 4: deleting a stage that holds objects asks first and asks which stage receives them (`reassign_to`); one without
## objects asks without the choice.
func test_deleting_a_stage_asks_which_stage_receives_its_objects() -> void:
	_replies["stage.delete"] = _res({"id": "s-2", "reassigned": 1})
	var shell := await _make_shell()
	var dialog := await _open_stages(shell)
	dialog.select_stage("s-2")
	dialog.button(&"delete").pressed.emit()
	await _settle()
	var confirm := dialog.delete_confirmation()
	assert_bool(confirm.visible).is_true()
	assert_str(dialog.delete_question_label().text).is_equal(StagesDialog.delete_question(_stages[1]))
	var picker := dialog.reassign_picker()
	assert_bool(picker.is_visible_in_tree()).is_true()
	assert_int(picker.item_count).is_equal(3)
	assert_str(picker.get_item_text(0)).is_equal(tr("No stage"))
	assert_array(_asked("stage.delete")).is_empty()
	picker.select(2)
	confirm.confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_array(_asked("stage.delete")).is_equal([{"id": "s-2", "reassign_to": "s-3"}])
	dialog.select_stage("s-1")
	dialog.button(&"delete").pressed.emit()
	await _settle()
	assert_bool(dialog.reassign_picker().is_visible_in_tree()).is_false()
	confirm.confirmed.emit()
	await _until(func() -> bool: return not dialog.is_busy())
	assert_dict(_asked("stage.delete")[1]).is_equal({"id": "s-1"})
	shell.close_dialogs()


## Acceptance 5: Escape closes the Stages dialog and the focus returns where it came from.
func test_escape_closes_the_stages_dialog_and_returns_the_focus() -> void:
	var shell := await _make_shell()
	# A control outside the view: the shell itself gives the view the keys when nothing has them, so a start in the view
	# would pass without the dialog returning the focus.
	var start := shell.layers_panel().tree()
	start.grab_focus()
	await _settle()
	var dialog := await _open_stages(shell)
	_tap(KEY_ESCAPE)
	await _settle()
	await _settle()
	assert_bool(dialog.visible).is_false()
	assert_object(get_viewport().gui_get_focus_owner()).is_same(start)
