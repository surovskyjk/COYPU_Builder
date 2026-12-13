extends GdUnitTestSuite
## The assembly editor (T-194): its snapping, its drawing, its edits, its undo and its saving, against a fake backend that answers
## `assembly.edit`, `assembly.preview`, `assembly.format` and `catalogue.import` as the backend does and records what it is sent.
##
## Contract item 1 and the mutant "the client composes a transform": the MultiMesh buffers are the reply's rows bit for bit, rows
## no composition of the attach frames can give. Criterion 3 on the client's side and the mutant "the snap radius ignored": a drop
## 0.3 m from the bracket attaches there by the entry's own point; a drop 0.6 m away sends nothing. Contract items 2 to 5: every
## structured edit is one `assembly.edit`, undo steps through texts, saving is one `catalogue.import` of the canonical text, the turn
## steps are 15° and 5° with Shift, and a refusal keeps the text and shows its key's sentence.

const MAST_SHA := "a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1"
const CANTILEVER_SHA := "b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2"
const BENCH_SHA := "c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3c3"
const ASSEMBLY_SHA := "d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4d4"
const TEXT_EMPTY := "schema: coypu/assembly/1\nname: new_assembly\nparts: []\nlicence: CC0-1.0\nattribution: the author\n"
const TEXT_MAST := "# kept\nschema: coypu/assembly/1\nname: new_assembly\nparts:\n  - name: mast\n    item: catenary_mast_h\n"
const TEXT_BOTH := TEXT_MAST + "  - name: cantilever\n    item: cantilever_simple\n    attach: {to: mast.bracket, point: root}\n"
const TEXT_TURNED := TEXT_MAST + "  - name: cantilever\n    item: cantilever_simple\n    attach: {to: mast.bracket, point: root, rotation: 15}\n"
const TEXT_ARM := TEXT_MAST + "  - name: arm\n    item: cantilever_simple\n    attach: {to: mast.bracket, point: root}\n"
const TEXT_CANONICAL := "schema: coypu/assembly/1\nname: two_parts\nparts: []\n"
# The backend's rows: a turn of 30° about Godot's y and a shift, and a cantilever turned and shifted again. No product of the
# attach frames below gives them, so a client that composed its own transforms would draw other numbers.
const MAST_ROW := [0.8660254, 0.0, 0.5, 1.25, 0.0, 1.0, 0.0, 0.0, -0.5, 0.0, 0.8660254, -2.5]
const CANTILEVER_ROW := [0.0, -1.0, 0.0, 0.95, 1.0, 0.0, 0.0, 6.5, 0.0, 0.0, 1.0, -2.125]
const BASE := Vector3(1.25, 0.0, -2.5)
const BRACKET := Vector3(0.95, 6.5, -2.5)
const TOP := Vector3(1.25, 8.0, -2.5)

var _calls: Array = []
var _refusal: IpcEnvelope = null
var _texts := {}  # text -> preview reply {result, blobs}
var _edited: Array = []  # the texts each assembly.edit answers, in order
var _paths: Array[String] = []


func before_test() -> void:
	_calls.clear()
	_refusal = null
	_edited.clear()
	_texts = {
		TEXT_EMPTY: _reply_of([], [], PackedFloat32Array(), [], PackedFloat32Array()),
		TEXT_MAST: _mast_reply(),
		TEXT_BOTH: _both_reply(0.0),
		TEXT_TURNED: _both_reply(15.0),
		TEXT_ARM: _arm_reply(),
	}


func after_test() -> void:
	for path in _paths:
		DirAccess.remove_absolute(ProjectSettings.globalize_path(path))
	_paths.clear()


static func _row(at: Vector3, turned: bool = false) -> Array:
	if turned:
		return [0.0, 0.0, 1.0, at.x, 0.0, 1.0, 0.0, at.y, -1.0, 0.0, 0.0, at.z]
	return [1.0, 0.0, 0.0, at.x, 0.0, 1.0, 0.0, at.y, 0.0, 0.0, 1.0, at.z]


static func _rows(rows: Array) -> PackedFloat32Array:
	var out := PackedFloat32Array()
	for row: Array in rows:
		out.append_array(PackedFloat32Array(row))
	return out


func _reply_of(parts: Array, instances: Array, transforms: PackedFloat32Array, points: Array, point_rows: PackedFloat32Array) -> Dictionary:
	return {
		"result": {"seq": 0, "superseded": false, "name": "new_assembly", "parameters": [{"name": "mast_height", "text": "8 m"}],
			"parts": parts, "instances": instances, "points": points, "refusal": null},
		"blobs": {"transforms": transforms, "points": point_rows},
	}


func _mast_part() -> Dictionary:
	return {"name": "mast", "ref_kind": "item", "ref": "catenary_mast_h", "parent": "", "parent_point": "", "own_point": "",
		"rotation_deg": 0.0, "parameters": [{"name": "height", "text": "mast_height"}], "line": 5}


func _mast_reply() -> Dictionary:
	return _reply_of([_mast_part()], [{"part": "mast", "item": MAST_SHA, "mesh_key": "k_mast"}], _rows([MAST_ROW]),
		["mast.base", "mast.bracket", "mast.top"], _rows([_row(BASE), _row(BRACKET, true), _row(TOP)]))


func _both_reply(rotation: float) -> Dictionary:
	var cantilever := {"name": "cantilever", "ref_kind": "item", "ref": "cantilever_simple", "parent": "mast", "parent_point": "bracket",
		"own_point": "root", "rotation_deg": rotation, "parameters": [], "line": 7}
	return _reply_of([_mast_part(), cantilever],
		[{"part": "mast", "item": MAST_SHA, "mesh_key": "k_mast"}, {"part": "cantilever", "item": CANTILEVER_SHA, "mesh_key": "k_cant"}],
		_rows([MAST_ROW, CANTILEVER_ROW]), ["cantilever.a", "mast.base", "mast.bracket", "mast.top"],
		_rows([_row(Vector3(0.95, 6.5, -5.0)), _row(BASE), _row(BRACKET, true), _row(TOP)]))


func _arm_reply() -> Dictionary:
	var reply := _both_reply(0.0)
	var parts: Array = (reply["result"] as Dictionary)["parts"]
	parts[1]["name"] = "arm"
	return reply


func _res(result: Dictionary, blobs: Dictionary = {}) -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "res"
	envelope.result = result
	envelope.error = {}
	envelope.blobs = blobs
	return envelope


func _err(key: String, args: Dictionary, message: String = "refused") -> IpcEnvelope:
	var envelope := IpcEnvelope.new()
	envelope.type = "err"
	envelope.result = {}
	envelope.error = {"code": "E_BAD_PARAMS", "message": message, "key": key, "args": args}
	envelope.blobs = {}
	return envelope


## The fake backend, a coroutine as `Backend.request` is.
func _fake(method: String, params: Dictionary) -> IpcEnvelope:
	_calls.append({"method": method, "params": params.duplicate(true)})
	await get_tree().process_frame
	match method:
		"assembly.edit":
			if _refusal != null:
				return _refusal
			return _res({"text": _edited.pop_front() if not _edited.is_empty() else String(params["text"]), "sha256": ASSEMBLY_SHA})
		"assembly.preview":
			var text := String(params["text"])
			if not _texts.has(text):
				return _res({"seq": params["seq"], "superseded": false, "parts": [], "instances": [], "points": [], "parameters": [],
					"refusal": {"key": "placement.definition", "message": "line 4: not a mapping", "line": 4, "column": 3, "args": {}}},
					{"transforms": PackedFloat32Array(), "points": PackedFloat32Array()})
			var reply: Dictionary = _texts[text]
			var result: Dictionary = (reply["result"] as Dictionary).duplicate(true)
			result["seq"] = params["seq"]
			return _res(result, reply["blobs"])
		"assembly.format":
			return _res({"text": TEXT_CANONICAL, "sha256": ASSEMBLY_SHA})
		"catalogue.import":
			return _res({"name": "two_parts", "definition": "assembly", "sha256": ASSEMBLY_SHA, "revision": 7, "added": [ASSEMBLY_SHA]})
	return _err("E_NOT_FOUND", {}, "no mesh in the fake")


func _calls_of(method: String) -> Array:
	return _calls.filter(func(call: Dictionary) -> bool: return call["method"] == method).map(
		func(call: Dictionary) -> Dictionary: return call["params"])


func _catalogue() -> LibraryCatalogue:
	var catalogue := LibraryCatalogue.new()
	catalogue.set_entries([
		{"name": "catenary_mast_h", "definition": "item", "sha256": MAST_SHA, "attach_points": ["base", "bracket", "top"],
			"parameters": [{"name": "height", "default": 8.0, "dimension": "length", "text": "8 m"}]},
		{"name": "cantilever_simple", "definition": "item", "sha256": CANTILEVER_SHA, "attach_points": ["a", "b", "root"],
			"parameters": [{"name": "reach", "default": 3.0, "dimension": "length", "text": "3 m"}]},
		{"name": "bench", "definition": "item", "sha256": BENCH_SHA, "attach_points": []},
	])
	return catalogue


func _editor(text: String = TEXT_MAST) -> AssemblyEditor:
	var editor: AssemblyEditor = auto_free(AssemblyEditor.new(null, _catalogue()))
	editor.requester = Callable(self, "_fake")
	add_child(editor)
	await editor.open_text(text)
	return editor


# --- pure helpers ------------------------------------------------------------------------------------------

func test_the_preview_seq_rises_above_the_previous_one_and_the_clock() -> void:
	var clock := Time.get_ticks_usec()
	var first := AssemblyEditor.next_seq(0)
	assert_int(first).is_greater_equal(clock)
	assert_int(AssemblyEditor.next_seq(first)).is_greater(first)
	var ahead := clock + 1_000_000_000
	assert_int(AssemblyEditor.next_seq(ahead)).is_equal(ahead + 1)


func test_the_own_point_is_base_then_root_then_the_first_by_name() -> void:
	assert_str(AttachSnap.own_point({"attach_points": ["top", "base", "bracket"]})).is_equal("base")
	assert_str(AttachSnap.own_point({"attach_points": ["a", "b", "root"]})).is_equal("root")
	assert_str(AttachSnap.own_point({"attach_points": ["start", "end"]})).is_equal("end")
	assert_str(AttachSnap.own_point({"attach_points": []})).is_empty()


## The mutant "the snap radius ignored": a candidate beyond 0.5 m is none.
func test_the_snap_takes_the_nearest_point_within_half_a_metre_of_the_ray() -> void:
	var snap := AttachSnap.new()
	snap.set_frames(["mast.base", "mast.bracket", "mast.top"], _rows([_row(BASE), _row(BRACKET, true), _row(TOP)]))
	var near := snap.nearest_to_ray(BRACKET + Vector3(-10.0, 0.0, 0.3), Vector3.RIGHT)
	assert_str(String(near.get("name", ""))).is_equal("mast.bracket")
	assert_str(String(near.get("part", ""))).is_equal("mast")
	assert_str(String(near.get("point", ""))).is_equal("bracket")
	assert_float(float(near["distance"])).is_equal_approx(0.3, 1e-6)
	assert_dict(snap.nearest_to_ray(BRACKET + Vector3(-10.0, 0.0, 0.6), Vector3.RIGHT)).is_empty()
	assert_dict(snap.nearest_to_ray(BRACKET + Vector3(-10.0, 0.0, 0.51), Vector3.RIGHT)).is_empty()
	assert_str(String(snap.nearest_to_point(TOP + Vector3(0.0, 0.2, 0.0)).get("name", ""))).is_equal("mast.top")
	assert_dict(snap.nearest_to_point(TOP + Vector3(0.0, 0.7, 0.0))).is_empty()
	assert_vector(snap.position_of("mast.bracket") as Vector3).is_equal(BRACKET)


func test_refusals_show_the_sentence_of_their_key_with_its_arguments() -> void:
	var too_many := AssemblyEditor.refusal_text({"code": "E_BAD_PARAMS", "message": "an assembly holds at most 256 parts, not 257",
		"key": "placement.too_many_parts", "args": {"count": 257, "limit": 256}})
	assert_str(too_many).contains("256").contains("257")
	assert_str(too_many).is_not_equal("an assembly holds at most 256 parts, not 257")
	assert_str(AssemblyEditor.refusal_text({"key": "placement.cycle", "args": {"part": "self_part"}})).contains("self_part")
	assert_str(AssemblyEditor.refusal_text({"key": "placement.unknown_point", "args": {"point": "mast.nowhere"}})).contains("mast.nowhere")
	assert_str(AssemblyEditor.refusal_text({"key": "placement.expression", "args": {}})).contains("old value stays")
	assert_str(AssemblyEditor.refusal_text({"key": "placement.part_in_use", "args": {"part": "mast", "by": "cantilever"}})) \
		.contains("cantilever").contains("mast")
	assert_str(AssemblyEditor.refusal_text({"key": "placement.someday", "message": "the backend's sentence"})).is_equal("the backend's sentence")


# --- drawing: contract item 1 ------------------------------------------------------------------------------

## Contract item 1 and the mutant "the client composes a transform": each key's buffer is the reply's rows bit for bit, the attach
## points are drawn by their frames' rows, and the chosen part's highlight is its own rows.
func test_the_instances_and_points_are_drawn_with_the_backends_rows_unchanged() -> void:
	var editor := await _editor(TEXT_BOTH)
	assert_array(editor.drawn_keys()).contains_exactly_in_any_order(["k_mast", "k_cant"])
	assert_bool(editor.buffer("k_mast") == PackedFloat32Array(MAST_ROW)).is_true()
	assert_bool(editor.buffer("k_cant") == PackedFloat32Array(CANTILEVER_ROW)).is_true()
	var points: PackedFloat32Array = (_texts[TEXT_BOTH]["blobs"] as Dictionary)["points"]
	assert_bool(editor.point_buffer() == points).is_true()
	editor.select_part("cantilever")
	assert_bool(editor.highlight_buffer("k_cant") == PackedFloat32Array(CANTILEVER_ROW)).is_true()
	assert_bool(editor.highlight_buffer("k_mast").is_empty()).is_true()
	assert_str(editor.selected()).is_equal("cantilever")


func test_the_parts_tree_puts_each_part_under_the_part_it_attaches_to() -> void:
	var editor := await _editor(TEXT_BOTH)
	var root := editor.parts_tree().get_root()
	assert_str(String(root.get_metadata(0))).is_empty()
	var mast := root.get_child(0)
	assert_str(mast.get_text(0)).is_equal("mast")
	assert_str(mast.get_text(1)).is_equal("catenary_mast_h")
	assert_str(mast.get_child(0).get_text(0)).is_equal("cantilever")


# --- drops: criterion 3 and contract item 2 ----------------------------------------------------------------

func test_the_first_drop_makes_the_root_without_a_point() -> void:
	var editor := await _editor(TEXT_EMPTY)
	_edited.append(TEXT_MAST)
	assert_bool(await editor.drop(MAST_SHA, Vector3(0.0, 50.0, 0.0), Vector3.DOWN)).is_true()
	var edits := _calls_of("assembly.edit")
	assert_int(edits.size()).is_equal(1)
	assert_dict(edits[0]["op"]).is_equal({"kind": "add_part", "ref": "catenary_mast_h"})
	assert_str(String(edits[0]["text"])).is_equal(TEXT_EMPTY)
	assert_str(editor.text()).is_equal(TEXT_MAST)
	assert_str(String(editor.parts()[0]["name"])).is_equal("mast")


## Criterion 3, the client's side, and the mutant "the snap radius ignored".
func test_a_drop_03_m_from_the_bracket_attaches_there_and_one_06_m_away_attaches_nothing() -> void:
	var editor := await _editor(TEXT_MAST)
	assert_bool(await editor.drop(CANTILEVER_SHA, BRACKET + Vector3(-10.0, 0.0, 0.6), Vector3.RIGHT)).is_false()
	assert_int(_calls_of("assembly.edit").size()).is_equal(0)
	assert_str(editor.text()).is_equal(TEXT_MAST)
	assert_str(editor.status_text()).is_not_empty()
	_edited.append(TEXT_BOTH)
	assert_bool(await editor.drop(CANTILEVER_SHA, BRACKET + Vector3(-10.0, 0.0, 0.3), Vector3.RIGHT)).is_true()
	var edits := _calls_of("assembly.edit")
	assert_int(edits.size()).is_equal(1)
	assert_dict(edits[0]["op"]).is_equal(
		{"kind": "add_part", "ref": "cantilever_simple", "parent": "mast", "parent_point": "bracket", "own_point": "root"})
	assert_str(editor.text()).is_equal(TEXT_BOTH)
	assert_bool(editor.buffer("k_cant") == PackedFloat32Array(CANTILEVER_ROW)).is_true()
	assert_float(editor.last_drop_ms()).is_greater_equal(0.0)


## A drag over the preview: the candidate under the pointer is highlighted, and a drop there sends the pair; the camera's own ray.
func test_a_drag_highlights_the_nearest_point_and_the_drop_attaches_to_it() -> void:
	var editor := await _editor(TEXT_MAST)
	var camera := editor.preview_camera()
	var at := camera.unproject_position(BRACKET)
	var hit := editor.hover_at(CANTILEVER_SHA, at)
	assert_str(String(hit.get("name", ""))).is_equal("mast.bracket")
	assert_dict(editor.candidate()).is_equal(hit)
	assert_dict(editor.hover_at(CANTILEVER_SHA, at + Vector2(250.0, 0.0))).is_empty()
	_edited.append(TEXT_BOTH)
	assert_bool(await editor.drop_at(CANTILEVER_SHA, at)).is_true()
	assert_str(String(_calls_of("assembly.edit")[0]["op"]["parent_point"])).is_equal("bracket")
	assert_dict(editor.candidate()).is_empty()


func test_an_entry_without_points_cannot_attach() -> void:
	var editor := await _editor(TEXT_MAST)
	assert_bool(await editor.drop(BENCH_SHA, BRACKET + Vector3(-10.0, 0.0, 0.1), Vector3.RIGHT)).is_false()
	assert_int(_calls_of("assembly.edit").size()).is_equal(0)
	assert_str(editor.status_text()).contains("bench")


# --- rotation, parameters, names: contract items 3 and 4 ---------------------------------------------------

func test_a_turn_step_is_15_degrees_and_5_with_shift_about_the_attach_axis() -> void:
	assert_float(AssemblyEditor.rotation_step(false)).is_equal(15.0)
	assert_float(AssemblyEditor.rotation_step(true)).is_equal(5.0)
	var editor := await _editor(TEXT_BOTH)
	editor.select_part("cantilever")
	_edited.append(TEXT_TURNED)
	assert_bool(await editor.rotate_selected(1)).is_true()
	assert_dict(_calls_of("assembly.edit")[0]["op"]).is_equal({"kind": "set_rotation", "name": "cantilever", "about_deg": 15.0})
	assert_float(float(editor.part("cantilever")["rotation_deg"])).is_equal(15.0)
	await editor.rotate_selected(1, true)
	assert_dict(_calls_of("assembly.edit")[1]["op"]).is_equal({"kind": "set_rotation", "name": "cantilever", "about_deg": 20.0})
	await editor.rotate_selected(-1)
	assert_float(float(_calls_of("assembly.edit")[2]["op"]["about_deg"])).is_equal(0.0)
	var spin := editor.grid().find_child("Rotation", true, false) as SpinBox
	assert_object(spin).is_not_null()
	assert_float(spin.value).is_equal(15.0)
	editor.select_part("mast")
	assert_object(editor.grid().find_child("Rotation", true, false)).is_null()


## Contract item 4: a passed-down parameter shows its expression of the assembly's parameter, the definition's default is the
## placeholder, and the assembly's parameters can be linked from the menu.
func test_a_passed_parameter_shows_its_expression_and_the_default_beside_it() -> void:
	var editor := await _editor(TEXT_BOTH)
	editor.select_part("mast")
	var field := editor.grid().find_child("Pass_height", true, false) as LineEdit
	assert_str(field.text).is_equal("mast_height")
	assert_str(field.placeholder_text).is_equal("8 m")
	var link := editor.grid().find_child("Link_height", true, false) as MenuButton
	assert_int(link.get_popup().item_count).is_equal(1)
	assert_str(link.get_popup().get_item_text(0)).is_equal("mast_height")
	link.get_popup().index_pressed.emit(0)
	await get_tree().process_frame
	await get_tree().process_frame
	assert_dict(_calls_of("assembly.edit")[0]["op"]).is_equal({"kind": "set_parameter", "name": "mast", "key": "height", "value": "mast_height"})


## Contract items 4 and 5 and criterion 4: a refused expression keeps the text, the undo stack and the field's old value, and shows
## the key's sentence; so does a part over the cap.
func test_a_refused_edit_keeps_the_text_and_shows_the_sentence_of_its_key() -> void:
	var editor := await _editor(TEXT_BOTH)
	editor.select_part("mast")
	_refusal = _err("placement.expression", {"path": "parts.0.parameters.height", "line": 6, "column": 15})
	assert_bool(await editor.set_parameter("mast", "height", "mast_height +")).is_false()
	assert_str(editor.text()).is_equal(TEXT_BOTH)
	assert_array(editor.undo_texts()).is_empty()
	assert_str(editor.status_text()).contains("old value stays")
	# The Text tab marks the line of the part the edit named (the mast's, line 5), not the line of the text the backend refused.
	assert_int(editor.text_view().marked_line()).is_equal(4)
	assert_str((editor.grid().find_child("Pass_height", true, false) as LineEdit).text).is_equal("mast_height")
	_refusal = _err("placement.too_many_parts", {"count": 257, "limit": 256})
	assert_bool(await editor.drop(CANTILEVER_SHA, BRACKET + Vector3(-10.0, 0.0, 0.1), Vector3.RIGHT)).is_false()
	assert_str(editor.status_text()).contains("256").contains("257")
	assert_str(editor.text()).is_equal(TEXT_BOTH)


func test_rename_and_remove_are_edits_that_keep_the_choice() -> void:
	var editor := await _editor(TEXT_BOTH)
	editor.select_part("cantilever")
	_edited.append(TEXT_ARM)
	await editor.rename_part("cantilever", "arm")
	assert_dict(_calls_of("assembly.edit")[0]["op"]).is_equal({"kind": "rename", "name": "cantilever", "to": "arm"})
	assert_str(editor.selected()).is_equal("arm")
	assert_str((editor.grid().find_child("PartName", true, false) as LineEdit).text).is_equal("arm")
	_edited.append(TEXT_MAST)
	await editor.remove_part("arm")
	assert_dict(_calls_of("assembly.edit")[1]["op"]).is_equal({"kind": "remove_part", "name": "arm"})
	assert_str(editor.selected()).is_empty()
	assert_str(editor.text()).is_equal(TEXT_MAST)


# --- undo, the text tab and saving: contract item 2 --------------------------------------------------------

func test_undo_and_redo_step_through_the_texts_the_editor_held() -> void:
	var editor := await _editor(TEXT_EMPTY)
	_edited.append_array([TEXT_MAST, TEXT_BOTH])
	await editor.drop(MAST_SHA, Vector3.ZERO, Vector3.DOWN)
	await editor.drop(CANTILEVER_SHA, BRACKET + Vector3(-10.0, 0.0, 0.2), Vector3.RIGHT)
	assert_array(editor.undo_texts()).is_equal([TEXT_EMPTY, TEXT_MAST])
	assert_bool(editor.is_modified()).is_true()
	editor.undo()
	assert_str(editor.text()).is_equal(TEXT_MAST)
	assert_str(editor.text_view().editor().text).is_equal(TEXT_MAST)
	editor.undo()
	assert_str(editor.text()).is_equal(TEXT_EMPTY)
	assert_bool(editor.is_modified()).is_false()
	editor.redo()
	editor.redo()
	assert_str(editor.text()).is_equal(TEXT_BOTH)
	assert_array(editor.redo_texts()).is_empty()
	for _frame in 6:
		await get_tree().process_frame
	assert_bool(editor.buffer("k_cant") == PackedFloat32Array(CANTILEVER_ROW)).is_true()


## The Text tab: a refused text is marked at its line and changes nothing; a good one becomes the assembly's, one undo step.
func test_the_text_tab_marks_a_refused_line_and_applies_a_good_text() -> void:
	var editor := await _editor(TEXT_MAST)
	assert_bool(await editor.apply_text("schema: coypu/assembly/1\nname: x\nparts:\n  - oops\n")).is_false()
	assert_str(editor.text()).is_equal(TEXT_MAST)
	assert_int(editor.text_view().marked_line()).is_equal(3)
	assert_str(editor.text_view().message()).is_not_empty()
	assert_str(editor.status_text()).is_empty()
	assert_bool(await editor.apply_text(TEXT_BOTH)).is_true()
	assert_str(editor.text()).is_equal(TEXT_BOTH)
	assert_array(editor.undo_texts()).is_equal([TEXT_MAST])
	assert_int(editor.text_view().marked_line()).is_equal(-1)
	assert_array(editor.drawn_keys()).contains_exactly_in_any_order(["k_mast", "k_cant"])


func test_the_text_tab_apply_button_sends_the_typed_text() -> void:
	var editor := await _editor(TEXT_MAST)
	editor.text_view().editor().text = TEXT_BOTH
	editor.text_view().editor().text_changed.emit()
	assert_bool(editor.text_view().apply_button().disabled).is_false()
	editor.text_view().apply_button().pressed.emit()
	for _frame in 4:
		await get_tree().process_frame
	assert_str(editor.text()).is_equal(TEXT_BOTH)


## Save to project: the canonical text, one `catalogue.import`; the editor then holds the canonical text and is not modified.
func test_save_to_project_imports_the_canonical_text_once() -> void:
	var editor := await _editor(TEXT_BOTH)
	var saved: Array = []
	editor.saved.connect(func(sha: String, assembly_name: String) -> void: saved.append([sha, assembly_name]))
	var result := await editor.save_to_project()
	assert_str(String(result["sha256"])).is_equal(ASSEMBLY_SHA)
	assert_array(_calls_of("assembly.format")).is_equal([{"text": TEXT_BOTH}])
	assert_array(_calls_of("catalogue.import")).is_equal([{"text": TEXT_CANONICAL}])
	assert_array(saved).is_equal([[ASSEMBLY_SHA, "two_parts"]])
	assert_str(editor.text()).is_equal(TEXT_CANONICAL)
	assert_bool(editor.is_modified()).is_false()


func test_save_as_file_writes_the_canonical_text_byte_for_byte() -> void:
	var editor := await _editor(TEXT_BOTH)
	var path := "user://t194_unit_%d.yaml" % Time.get_ticks_usec()
	_paths.append(path)
	assert_bool(await editor.save_to_file(path)).is_true()
	assert_bool(FileAccess.get_file_as_bytes(path) == TEXT_CANONICAL.to_utf8_buffer()).is_true()
	assert_array(_calls_of("catalogue.import")).is_empty()


func test_orbiting_turns_the_camera_about_the_assembly_and_keeps_its_distance() -> void:
	var editor := await _editor(TEXT_BOTH)
	var camera := editor.preview_camera()
	var target := editor.orbit_target()
	var before := camera.global_position
	var distance := before.distance_to(target)
	editor.orbit(0.5, 0.1)
	assert_float(camera.global_position.distance_to(before)).is_greater(0.1)
	assert_float(camera.global_position.distance_to(target)).is_equal_approx(distance, 1e-3)
	assert_float((-camera.global_basis.z).dot((target - camera.global_position).normalized())).is_equal_approx(1.0, 1e-4)


# --- the entry points in the library -----------------------------------------------------------------------

## New assembly… opens the editor; Edit assembly… is offered for an assembly with its text, by the button and by a right click.
func test_the_library_offers_new_assembly_and_edit_assembly_for_an_assembly() -> void:
	var catalogue := _catalogue()
	var entries := catalogue.entries()
	entries.append({"name": "two_parts", "definition": "assembly", "sha256": ASSEMBLY_SHA, "text": TEXT_BOTH, "attach_points": []})
	catalogue.set_entries(entries)
	var panel: LibraryPanel = auto_free(LibraryPanel.new())
	add_child(panel)
	panel.bind(catalogue)
	var asked: Array = []
	panel.new_assembly_requested.connect(func() -> void: asked.append("new"))
	panel.edit_assembly_requested.connect(func(sha: String) -> void: asked.append(sha))
	panel.new_assembly_button().pressed.emit()
	panel.choose(MAST_SHA)
	assert_bool(panel.edit_assembly_button().disabled).is_true()
	assert_bool(panel.is_editable_assembly(MAST_SHA)).is_false()
	panel.choose(ASSEMBLY_SHA)
	assert_bool(panel.edit_assembly_button().disabled).is_false()
	panel.edit_assembly_button().pressed.emit()
	panel.row(ASSEMBLY_SHA).select(0)
	panel.tree().item_mouse_selected.emit(Vector2(4.0, 4.0), MOUSE_BUTTON_RIGHT)
	assert_bool(panel.row_menu().visible).is_true()
	panel.row_menu().id_pressed.emit(LibraryPanel.MENU_EDIT_ASSEMBLY)
	assert_array(asked).is_equal(["new", ASSEMBLY_SHA, ASSEMBLY_SHA])
	panel.row_menu().hide()


## The palette lists the library's entries, and a search keeps those whose name holds every word.
func test_the_palette_lists_the_library_and_filters_by_name() -> void:
	var editor := await _editor(TEXT_MAST)
	var names: Array = []
	for row in editor.palette().get_root().get_children():
		names.append(row.get_text(0))
	assert_array(names).contains_exactly(["catenary_mast_h", "cantilever_simple", "bench"])
	var search := editor.find_child("Search", true, false) as LineEdit
	search.text = "cant"
	search.text_changed.emit("cant")
	assert_int(editor.palette().get_root().get_child_count()).is_equal(1)
	assert_str(editor.palette().get_root().get_child(0).get_text(0)).is_equal("cantilever_simple")
