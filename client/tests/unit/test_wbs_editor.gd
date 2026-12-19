extends GdUnitTestSuite
## The WBS editor and the Inspector's WBS row (T-214 B, contract 6, acceptance criterion 5 and the `entity.set_wbs` mutant): the tree
## from `wbs.list`; add, add under, rename, move by Alt+arrows and by a drop, and delete with "Move its objects to…" when the node is in
## use, each one command; the example template read from the backend's package data; Assign selection with the selected objects' ids;
## Ctrl+Z; and the Inspector row's effective code, its reason and its picker. A fake keeps the WBS and a history of it, as the backend
## does, and answers `wbs.effective` from the assignments.

const VARIANT := "0b1c2d3e-0000-4000-8000-000000000001"
const MAST_1 := "5e000000-0000-4000-8000-000000000001"
const MAST_2 := "5e000000-0000-4000-8000-000000000002"
const MAST_3 := "5e000000-0000-4000-8000-000000000003"

var _sent: Array[Dictionary] = []
var _nodes: Array[Dictionary] = []
var _assigned := {}  # entity id -> node id
var _history: Array = []
var _next_id := 0


func before_test() -> void:
	_sent.clear()
	_history.clear()
	_assigned.clear()
	_next_id = 0
	_nodes = [_node("w1", null, "1", "Earthworks"), _node("w2", null, "2", "Track"), _node("w21", "w2", "2.1", "Rails"),
		_node("w5", null, "5", "Overhead line")]


func after_test() -> void:
	Session.selection().clear()


static func _node(id: String, parent: Variant, code: String, name: String) -> Dictionary:
	return {"id": id, "parent_id": parent, "code": code, "name": name, "explicit": 0}


func _snapshot() -> void:
	_history.append([_nodes.duplicate(true), _assigned.duplicate()])


func _listed() -> Array:
	var out: Array = []
	for node: Dictionary in _nodes:
		var row := node.duplicate()
		row["explicit"] = _assigned.values().count(node["id"])
		out.append(row)
	return out


func _index_of(id: String) -> int:
	for index in _nodes.size():
		if _nodes[index]["id"] == id:
			return index
	return -1


func _under(id: String) -> PackedStringArray:
	var out := PackedStringArray([id])
	var grew := true
	while grew:
		grew = false
		for node: Dictionary in _nodes:
			if node["parent_id"] != null and out.has(String(node["parent_id"])) and not out.has(String(node["id"])):
				out.append(String(node["id"]))
				grew = true
	return out


func _refuse(key: String, args: Dictionary, message: String) -> IpcEnvelope:
	return ChecksFakes.envelope("err", {}, {"code": "E_BAD_PARAMS", "message": message, "key": key, "args": args})


func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_sent.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"wbs.list":
			return ChecksFakes.envelope("res", {"nodes": _listed(), "template_name": "Example", "template_hash": "x"})
		"stage.list":
			return ChecksFakes.envelope("res", {"stages": []})
		"wbs.create":
			_snapshot()
			_next_id += 1
			var id := "new-%d" % _next_id
			_nodes.append(_node(id, params.get("parent_id"), String(params["code"]), String(params["name"])))
			_nodes.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return String(a["code"]) < String(b["code"]))
			return ChecksFakes.envelope("res", {"id": id})
		"wbs.update":
			_snapshot()
			var node: Dictionary = _nodes[_index_of(String(params["id"]))]
			for key: String in ["code", "name"]:
				if params.has(key):
					node[key] = params[key]
			return ChecksFakes.envelope("res", {"id": params["id"]})
		"wbs.move":
			_snapshot()
			var node: Dictionary = _nodes[_index_of(String(params["id"]))]
			node["parent_id"] = params.get("parent_id")
			node["code"] = params["code"]
			return ChecksFakes.envelope("res", {"id": params["id"]})
		"wbs.delete":
			var gone := _under(String(params["id"]))
			var users := _assigned.keys().filter(func(entity: String) -> bool: return gone.has(String(_assigned[entity])))
			if not users.is_empty() and params.get("reassign_to") == null:
				return _refuse("wbs.in_use", {"count": users.size()}, "%d design rows use the node or its descendants: reassign them to another node first" % users.size())
			_snapshot()
			for entity: String in users:
				_assigned[entity] = params["reassign_to"]
			_nodes = _nodes.filter(func(node: Dictionary) -> bool: return not gone.has(String(node["id"])))
			return ChecksFakes.envelope("res", {"id": params["id"], "removed": gone.size(), "reassigned": users.size()})
		"wbs.apply_template":
			_snapshot()
			return ChecksFakes.envelope("res", {"hash": "x", "name": "Example", "created": 3})
		"entity.set_wbs":
			_snapshot()
			var changed := 0
			for entity: Variant in params["ids"]:
				if params["wbs_id"] == null:
					changed += int(_assigned.erase(String(entity)))
				elif _assigned.get(String(entity)) != params["wbs_id"]:
					_assigned[String(entity)] = params["wbs_id"]
					changed += 1
			return ChecksFakes.envelope("res", {"changed": changed})
		"wbs.effective":
			var items: Array = []
			for entity: Variant in params["ids"]:
				var own: Variant = _assigned.get(String(entity))
				if own != null:
					items.append({"id": entity, "code": _nodes[_index_of(String(own))]["code"], "why": "explicit"})
				else:
					items.append({"id": entity, "code": "5", "why": "rule 3"})
			return ChecksFakes.envelope("res", {"items": items})
		"history.undo":
			if _history.is_empty():
				return _refuse("history.nothing_to_undo", {}, "Nothing to undo")
			var last: Array = _history.pop_back()
			_nodes = last[0]
			_assigned = last[1]
			return ChecksFakes.envelope("res", {"revision": 1})
	return ChecksFakes.envelope("res", {})


func _editor(shell: UiShell = null) -> QuantitiesEditor:
	var editor := QuantitiesEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_fake)
	return editor


func _wbs(editor: QuantitiesEditor) -> WbsEditor:
	var dialog := editor.wbs_editor()
	await dialog.open()
	return dialog


func _codes(dialog: WbsEditor) -> Array:
	var out: Array = []
	_walk(dialog.tree().get_root(), out)
	return out


func _walk(item: TreeItem, out: Array) -> void:
	if item == null:
		return
	for child: TreeItem in item.get_children():
		out.append("%s %s" % [child.get_text(WbsEditor.COL_CODE), child.get_text(WbsEditor.COL_NAME)])
		_walk(child, out)


func _commands() -> Array:
	return _sent.filter(func(entry: Dictionary) -> bool:
		return not ["wbs.list", "stage.list", "wbs.effective"].has(String(entry["method"])))


func _key(keycode: Key, alt := false, ctrl := false) -> InputEventKey:
	var event := InputEventKey.new()
	event.keycode = keycode
	event.physical_keycode = keycode
	event.pressed = true
	event.alt_pressed = alt
	event.ctrl_pressed = ctrl
	return event


# --- the tree and the form ------------------------------------------------------------------------------------------

func test_the_tree_shows_wbs_list_nested_with_the_assigned_counts() -> void:
	_assigned[MAST_1] = "w5"
	_assigned[MAST_2] = "w5"
	var dialog := await _wbs(_editor())
	assert_array(_codes(dialog)).is_equal(["1 Earthworks", "2 Track", "2.1 Rails", "5 Overhead line"])
	assert_bool(dialog.select_node("w21")).is_true()
	var rails := dialog.tree().get_selected()
	assert_str(rails.get_parent().get_text(WbsEditor.COL_CODE)).is_equal("2")
	assert_bool(dialog.select_node("w5")).is_true()
	assert_str(dialog.tree().get_selected().get_text(WbsEditor.COL_OBJECTS)).is_equal(Fmt.count(2))
	assert_bool(dialog.visible).is_true()
	dialog.hide()


func test_add_suggests_the_next_free_code_and_add_under_the_first_child_number() -> void:
	var dialog := await _wbs(_editor())
	dialog.select_node("w2")
	dialog.begin(WbsEditor.MODE_ADD)
	assert_bool(dialog.form().visible).is_true()
	assert_str(dialog.code_field().text).is_equal("3")
	dialog.name_field().text = "Structures"
	var made := await dialog.apply_form()
	assert_str(made.type).is_equal("res")
	assert_bool(dialog.form().visible).is_false()
	dialog.select_node("w2")
	dialog.begin(WbsEditor.MODE_ADD_UNDER)
	assert_str(dialog.code_field().text).is_equal("2.2")
	dialog.name_field().text = "Sleepers"
	await dialog.apply_form()
	var creates := _commands().filter(func(entry: Dictionary) -> bool: return entry["method"] == "wbs.create")
	assert_int(creates.size()).is_equal(2)
	assert_dict(creates[0]["params"]).is_equal({"code": "3", "name": "Structures", "parent_id": null})
	assert_dict(creates[1]["params"]).is_equal({"code": "2.2", "name": "Sleepers", "parent_id": "w2"})
	assert_array(_codes(dialog)).contains(["3 Structures", "2.2 Sleepers"])
	assert_str(dialog.selected_id()).is_equal("new-2")
	dialog.hide()


func test_rename_sends_only_what_changed() -> void:
	var dialog := await _wbs(_editor())
	dialog.select_node("w1")
	dialog.begin(WbsEditor.MODE_RENAME)
	assert_str(dialog.code_field().text).is_equal("1")
	assert_str(dialog.name_field().text).is_equal("Earthworks")
	dialog.name_field().text = "Earthworks and drainage"
	await dialog.apply_form()
	assert_array(_commands().map(func(entry: Dictionary) -> Dictionary: return entry["params"])).is_equal(
		[{"id": "w1", "name": "Earthworks and drainage"}])
	dialog.select_node("w1")
	dialog.begin(WbsEditor.MODE_RENAME)
	assert_object(await dialog.apply_form()).is_null()
	assert_int(_commands().size()).is_equal(1)
	dialog.hide()


func test_a_refused_code_is_shown_through_messages() -> void:
	var dialog := await _wbs(_editor())
	var refusing := func(method: String, params: Dictionary) -> IpcEnvelope:
		if method == "wbs.create":
			await get_tree().process_frame
			return _refuse("wbs.code_taken", {"code": "1"}, "The code 1 is taken")
		return await _fake(method, params)
	var session := dialog.get("_session") as QuantitiesSession
	session.set_request_override(refusing)
	dialog.begin(WbsEditor.MODE_ADD)
	dialog.code_field().text = "1"
	dialog.name_field().text = "Again"
	var reply := await dialog.apply_form()
	assert_str(reply.type).is_equal("err")
	assert_str(dialog.status_text()).is_equal(Messages.of_error(reply.error))
	assert_bool(dialog.form().visible).is_true()
	dialog.hide()


# --- move -----------------------------------------------------------------------------------------------------------

func test_the_codes_helpers_find_free_numbers() -> void:
	var taken := PackedStringArray(["1", "2", "2.1", "4"])
	assert_str(WbsEditor.free_code("", taken)).is_equal("3")
	assert_str(WbsEditor.free_code("", taken, 3)).is_equal("5")
	assert_str(WbsEditor.free_code("2", taken)).is_equal("2.2")
	assert_str(WbsEditor.free_code_below("", taken, 4)).is_equal("3")
	assert_str(WbsEditor.free_code_below("", taken, 2)).is_equal("")
	assert_int(WbsEditor.last_number("2.12")).is_equal(12)
	assert_int(WbsEditor.last_number("2.A")).is_equal(-1)


## Alt+Down moves a node after its next sibling's number, Alt+Up to the nearest free number before it, Alt+Right under the node before
## it, and Alt+Left beside its parent; each is one `wbs.move`.
func test_alt_arrows_move_the_selected_node_one_command_each() -> void:
	var dialog := await _wbs(_editor())
	dialog.select_node("w1")
	var down := await dialog.move_by(KEY_DOWN)
	assert_str(down.type).is_equal("res")
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w1", "code": "3", "parent_id": null})
	await dialog.move_by(KEY_UP)
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w1", "code": "1", "parent_id": null})
	# Up from 1: there is no free number before it.
	assert_object(await dialog.move_by(KEY_UP)).is_null()
	assert_str(dialog.status_text()).contains("1")
	dialog.select_node("w5")
	await dialog.move_by(KEY_RIGHT)
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w5", "code": "2.2", "parent_id": "w2"})
	assert_str(dialog.selected_id()).is_equal("w5")
	await dialog.move_by(KEY_LEFT)
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w5", "code": "3", "parent_id": null})
	assert_int(_commands().size()).is_equal(4)
	# The keys reach the tree.
	dialog.select_node("w21")
	dialog.tree().grab_focus()
	await get_tree().process_frame
	dialog.tree().gui_input.emit(_key(KEY_LEFT, true))
	await await_millis(60)
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w21", "code": "4", "parent_id": null})
	dialog.hide()


func test_a_drop_puts_a_node_under_or_beside_another_and_never_into_itself() -> void:
	var dialog := await _wbs(_editor())
	await dialog.drop_on("w5", "w1", 0)
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w5", "code": "1.1", "parent_id": "w1"})
	await dialog.drop_on("w5", "w21", 1)
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w5", "code": "2.2", "parent_id": "w2"})
	assert_object(await dialog.drop_on("w2", "w21", 0)).is_null()
	assert_object(await dialog.drop_on("w2", "w2", 0)).is_null()
	assert_int(_commands().size()).is_equal(2)
	dialog.hide()


# --- delete ---------------------------------------------------------------------------------------------------------

func test_delete_in_use_offers_move_its_objects_to_and_does_both_in_one_command() -> void:
	_assigned[MAST_1] = "w21"
	var dialog := await _wbs(_editor())
	dialog.select_node("w2")
	var refused := await dialog.delete_selected()
	assert_str(refused.type).is_equal("err")
	assert_str(dialog.status_text()).is_equal(Messages.of_error(refused.error))
	assert_bool(dialog.move_row().visible).is_true()
	var targets := PackedStringArray()
	for index in dialog.move_targets().item_count:
		targets.append(String(dialog.move_targets().get_item_metadata(index)))
	assert_array(Array(targets)).is_equal(["w1", "w5"])
	var done := await dialog.delete_moving_to("w5")
	assert_str(done.type).is_equal("res")
	assert_dict(_commands()[-1]["params"]).is_equal({"id": "w2", "reassign_to": "w5"})
	assert_bool(dialog.move_row().visible).is_false()
	assert_array(_codes(dialog)).is_equal(["1 Earthworks", "5 Overhead line"])
	assert_str(String(_assigned[MAST_1])).is_equal("w5")
	dialog.hide()


# --- templates, assignment and undo (acceptance criterion 5) --------------------------------------------------------

func test_the_example_template_is_read_from_the_backend_s_package_data() -> void:
	var path := QuantitiesSession.example_wbs_path()
	assert_bool(FileAccess.file_exists(path)).append_failure_message(path).is_true()
	assert_str(path.get_file()).is_equal("example_wbs.yaml")
	var dialog := await _wbs(_editor())
	var applied := await dialog.apply_example()
	assert_str(applied.type).is_equal("res")
	var sent: Dictionary = _commands()[-1]["params"]
	assert_str(String(sent["text"])).is_equal(FileAccess.get_file_as_string(path))
	assert_str(dialog.status_text()).contains("Example")
	dialog.hide()


## Mutant: `entity.set_wbs` sent without the selection's ids. Assign selection sends the ids of the panel's selected row, each once.
func test_assign_selection_sends_the_selected_objects_ids() -> void:
	var editor := _editor()
	var dialog := await _wbs(editor)
	editor.set("_entities", PackedStringArray([MAST_1, MAST_2, MAST_1]))
	dialog.select_node("w5")
	var reply := await dialog.assign_selection()
	assert_str(reply.type).is_equal("res")
	var sent: Dictionary = _commands()[-1]
	assert_str(sent["method"]).is_equal("entity.set_wbs")
	assert_array(sent["params"]["ids"]).is_equal([MAST_1, MAST_2])
	assert_str(String(sent["params"]["wbs_id"])).is_equal("w5")
	# With nothing chosen in the panel, the view's selection is sent.
	editor.set("_entities", PackedStringArray())
	Session.selection().select(SelectionState.KIND_OBJECT, MAST_3)
	await dialog.assign_selection()
	assert_array(_commands()[-1]["params"]["ids"]).is_equal([MAST_3])
	await dialog.assign_selection(true)
	assert_object(_commands()[-1]["params"]["wbs_id"]).is_null()
	dialog.hide()


## Criterion 5: creating a node and assigning the selection to it, then undoing both, restores `wbs.list` and the effective codes.
func test_create_assign_and_undo_restore_the_list_and_the_effective_codes() -> void:
	var editor := _editor()
	var dialog := await _wbs(editor)
	var before := _listed()
	var effective_before := await editor.read_wbs_row(MAST_1)
	assert_dict(effective_before).is_equal({"id": MAST_1, "code": "5", "why": "rule 3"})
	dialog.begin(WbsEditor.MODE_ADD)
	dialog.name_field().text = "Signalling"
	await dialog.apply_form()
	editor.set("_entities", PackedStringArray([MAST_1]))
	await dialog.assign_selection()
	assert_dict(await editor.read_wbs_row(MAST_1)).is_equal({"id": MAST_1, "code": "3", "why": "explicit"})
	# Ctrl+Z in the dialog undoes the assignment, and one more step the new node.
	dialog.tree().grab_focus()
	dialog._input(_key(KEY_Z, false, true))
	await await_millis(60)
	await dialog.undo()
	assert_array(_listed()).is_equal(before)
	assert_array(_codes(dialog)).is_equal(["1 Earthworks", "2 Track", "2.1 Rails", "5 Overhead line"])
	assert_dict(await editor.read_wbs_row(MAST_1)).is_equal(effective_before)
	assert_int(_commands().filter(func(entry: Dictionary) -> bool: return entry["method"] == "history.undo").size()).is_equal(2)
	dialog.hide()


# --- the Inspector row ----------------------------------------------------------------------------------------------

func _shell_host() -> UiShell:
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600.0, 900.0)
	add_child(host)
	auto_free(host)
	var shell := (load("res://addons/coypu_shell/ui/shell/ui_shell.tscn") as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	return shell


## The row shows the backend's code and reason (`rule <n>`, then `explicit` after the picker), and its picker sends `entity.set_wbs`
## for the object.
func test_the_inspector_row_shows_the_backend_s_reason_and_its_picker_assigns() -> void:
	var shell := await _shell_host()
	var editor := _editor(shell)
	await editor.session().refresh_names()
	shell.inspector_panel().rebuilt.emit(InspectorPanel.SUBJECT_OBJECT, MAST_1)
	await await_millis(60)
	var row := editor.wbs_section()
	assert_object(row).is_not_null()
	assert_object(row.get_parent()).is_same(shell.inspector_panel().content())
	assert_bool(row.visible).is_true()
	assert_str(row.why()).is_equal("rule 3")
	assert_str(row.code_label().text).is_equal("5")
	# The code keeps its width beside the reason: a clipped label with no least width shows nothing.
	var label := row.code_label()
	var text_w := label.get_theme_font(&"font").get_string_size(label.text, HORIZONTAL_ALIGNMENT_LEFT, -1,
		label.get_theme_font_size(&"font_size")).x
	assert_float(label.get_combined_minimum_size().x).is_greater_equal(text_w)
	assert_str(row.why_label().text).is_equal(WbsInspectorSection.why_text("rule 3"))
	assert_str(row.why_label().tooltip_text).is_equal("rule 3")
	assert_int(row.picker().selected).is_equal(WbsInspectorSection.RULES_ITEM)
	row.pick("w1")
	await await_millis(80)
	assert_dict(_commands()[-1]["params"]).is_equal({"ids": [MAST_1], "wbs_id": "w1"})
	assert_str(row.why()).is_equal("explicit")
	assert_str(row.code_label().text).is_equal("1")
	assert_str(String(row.picker().get_item_metadata(row.picker().selected))).is_equal("w1")
	row.pick("")
	await await_millis(80)
	assert_object(_commands()[-1]["params"]["wbs_id"]).is_null()
	assert_str(row.why()).is_equal("rule 3")
	# Another subject: no row for the project.
	shell.inspector_panel().rebuilt.emit(InspectorPanel.SUBJECT_PROJECT, "")
	assert_object(editor.wbs_section()).is_null()


func test_the_reason_reads_as_a_sentence() -> void:
	assert_str(WbsInspectorSection.why_text("explicit")).is_equal("assigned here")
	assert_str(WbsInspectorSection.why_text("rule 12")).is_equal("by the template's rule 12")
	assert_str(WbsInspectorSection.why_text("unassigned")).is_equal("no node")
