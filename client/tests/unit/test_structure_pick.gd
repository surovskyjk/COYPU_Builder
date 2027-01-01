extends GdUnitTestSuite
## Picking a structure (T-260, contract 6; acceptance criterion 6): a click on a structure's mesh selects it, through its pick shape on
## the pick layer, and the Inspector shows it: the Structures section with that structure's row, where its edit (T-257's
## `edit_structure`) opens. The render origin is moved a few kilometres from the base point, and the backend is a mock.

const ORIGIN := Vector3(-2500.0, 0.0, 4000.0)
const DESIGN := "design-s"
const _SHELL_SCENE := "res://addons/coypu_shell/ui/shell/ui_shell.tscn"
## Two decks, 10 m by 6 m and 1 m thick, at x = 100 and x = 300 m along, tile-local about their anchors.
const ANCHORS := {"bridge-a": Vector3(100.0, 5.0, 0.0), "bridge-b": Vector3(300.0, 5.0, 0.0)}
const FAMILY := "2222222222222222222222222222222222222222222222222222222222222222"

## Whether the rows name their family, so that a picked structure's edit can open (T-257).
var _with_family := false
var _saved_tables: Variant


func before_test() -> void:
	Origin.shift_to(ORIGIN.x, ORIGIN.y, ORIGIN.z)
	_with_family = false
	_saved_tables = Session.get("_alignment_tables")


func after_test() -> void:
	Origin.shift_to(0.0, 0.0, 0.0)
	Session.selection().clear()
	Session.set("_alignment_tables", _saved_tables)


static func _box(reply: IpcEnvelope) -> void:
	var vertices := PackedVector3Array()
	for corner in 8:
		vertices.append(Vector3(5.0 if corner & 1 else -5.0, 0.5 if corner & 2 else -0.5, 3.0 if corner & 4 else -3.0))
	var normals := PackedVector3Array()
	normals.resize(8)
	normals.fill(Vector3.UP)
	reply.blobs["vertices"] = vertices
	reply.blobs["normals"] = normals
	reply.blobs["indices"] = PackedInt32Array([2, 3, 7, 2, 7, 6, 0, 5, 1, 0, 4, 5, 0, 1, 3, 0, 3, 2, 4, 6, 7, 4, 7, 5, 0, 2, 6, 0, 6, 4,
		1, 5, 7, 1, 7, 3])


static func _rows() -> Array:
	var rows: Array = []
	for id: String in ANCHORS:
		rows.append({"id": id, "alignment_id": DESIGN, "kind": "bridge", "family_name": "Deck", "s_from": ANCHORS[id].x - 5.0,
			"s_to": ANCHORS[id].x + 5.0, "flags": []})
	return rows


func _rows_shown() -> Array:
	var rows := _rows()
	if _with_family:
		for row: Dictionary in rows:
			row["family"] = FAMILY
	return rows


static func _families() -> Array:
	return [{"name": "deck", "sha256": FAMILY, "kind": "bridge", "form": "bridge", "source": "builtin", "modes": ["heavy_rail"],
		"parameters": {}, "specs": []}]


## A straight track of 401 rows a metre apart: the edit's tool reads it from the Session's cache, at once.
static func _table() -> AlignmentTable:
	var stations := PackedFloat32Array()
	var positions := PackedVector3Array()
	for i in 401:
		stations.append(float(i))
		positions.append(Vector3(float(i), 0.0, 0.0))
	var envelope := ChecksFakes.envelope("res", {"alignment_id": DESIGN, "row_count": 401, "station_start": 0.0, "station_end": 400.0})
	envelope.blobs = {"station": stations, "position": positions}
	return AlignmentTable.from_envelope(envelope)


func _request(method: String, params: Dictionary) -> IpcEnvelope:
	match method:
		"structure.list":
			return ChecksFakes.envelope("res", {"structures": _rows_shown(), "families": _families() if _with_family else []})
		"structure.mesh":
			var reply := ChecksFakes.envelope("res", {})
			var at: Vector3 = ANCHORS[String(params["id"])]
			reply.result = {"id": params["id"], "mesh": {"origin": [ORIGIN.x + at.x, ORIGIN.y + at.y, ORIGIN.z + at.z], "index_count": 36}}
			_box(reply)
			return reply
	return ChecksFakes.envelope("res", {})


## The render point at `along` metres on the deck's top, base-relative through the origin.
static func _on_deck(along: float) -> Vector3:
	return Origin.local_of(PackedFloat64Array([ORIGIN.x + along, ORIGIN.y + 5.5, ORIGIN.z]))


func test_a_ray_meets_the_structure_it_passes_through_first() -> void:
	var meshes := StructureMeshes.new()
	add_child(meshes)
	auto_free(meshes)
	meshes.set_request(_request)
	await meshes.show_structures(_rows())
	var hit := meshes.pick_ray(_on_deck(300.0) + Vector3(0.0, 30.0, 0.0), Vector3.DOWN)
	assert_str(String(hit.get("id", ""))).is_equal("bridge-b")
	assert_vector(hit["position"] as Vector3).is_equal_approx(_on_deck(300.0), Vector3.ONE * 1e-3)
	assert_dict(meshes.pick_ray(_on_deck(200.0) + Vector3(0.0, 30.0, 0.0), Vector3.DOWN)).is_empty()
	# a shift of the origin moves the shapes with the meshes at once
	Origin.shift_to(ORIGIN.x + 500.0, ORIGIN.y, ORIGIN.z)
	assert_str(String(meshes.pick_ray(_on_deck(100.0) + Vector3(0.0, 30.0, 0.0), Vector3.DOWN).get("id", ""))).is_equal("bridge-a")
	# a hidden structure is passed through
	meshes.instance_of("bridge-a").visible = false
	assert_dict(meshes.pick_ray(_on_deck(100.0) + Vector3(0.0, 30.0, 0.0), Vector3.DOWN)).is_empty()


## Acceptance criterion 6: a click on a structure selects it, and the Inspector shows the Structures section with its row.
func test_a_click_on_a_structure_selects_it_and_the_inspector_shows_it() -> void:
	var window_size := get_window().size
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600, 900)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var editor := StructureEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_request)
	# without a 3D world the editor keeps its meshes and its tool out of the tree: the test holds them
	add_child(editor.meshes())
	auto_free(editor.meshes())
	add_child(editor.tool())
	auto_free(editor.tool())
	await editor.refresh()
	var camera := Camera3D.new()
	add_child(camera)
	auto_free(camera)
	camera.position = _on_deck(100.0) + Vector3(0.0, 40.0, 0.0)
	camera.look_at(_on_deck(100.0), Vector3.FORWARD)
	var field: ContextField = auto_free(ContextField.new())
	field.set_camera(camera)
	var picker: ContextPicker = auto_free(ContextPicker.new())
	picker.setup(field)
	picker.add_source(editor.pick)
	var screen := camera.unproject_position(_on_deck(100.0))
	picker.press(screen)
	picker.release(screen)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_STRUCTURE))
	assert_str(Session.selection().id()).is_equal("bridge-a")
	var section: StructureInspectorSection = null
	for i in 10:
		await get_tree().process_frame
		section = editor.section()
		if section != null:
			break
	assert_object(section).is_not_null()
	assert_bool(shell.inspector_panel().content().is_ancestor_of(section)).is_true()
	assert_array(section.rows().map(func(row: Dictionary) -> String: return String(row["id"]))).is_equal(["bridge-a"])
	assert_object(section.delete_button("bridge-a")).is_not_null()
	# a click on empty ground clears the selection
	camera.position = _on_deck(200.0) + Vector3(0.0, 40.0, 0.0)
	camera.look_at(_on_deck(200.0), Vector3.FORWARD)
	var empty := camera.unproject_position(_on_deck(200.0))
	picker.press(empty)
	picker.release(empty)
	assert_str(String(Session.selection().kind())).is_equal(String(SelectionState.KIND_NONE))
	get_window().size = window_size


## T-257's seam: a click on a structure whose family is known opens its edit, and the Inspector's rebuild that the selection queues
## keeps the edit and opens its form in the picked structure's section, though the track's table was cached and the edit began first.
func test_a_click_on_a_structure_opens_its_edit_in_the_picked_structures_section() -> void:
	_with_family = true
	Session.set("_alignment_tables", {DESIGN: {"spacing_m": StructureEditor.TABLE_SPACING_M, "table": _table()}})
	var window_size := get_window().size
	get_window().size = Vector2i(1600, 900)
	var host := Control.new()
	host.set_anchors_preset(Control.PRESET_TOP_LEFT)
	host.size = Vector2(1600, 900)
	add_child(host)
	auto_free(host)
	var shell := (load(_SHELL_SCENE) as PackedScene).instantiate() as UiShell
	host.add_child(shell)
	await get_tree().process_frame
	var editor := StructureEditor.new()
	add_child(editor)
	auto_free(editor)
	editor.setup(null, null, shell)
	editor.set_request_override(_request)
	add_child(editor.meshes())
	auto_free(editor.meshes())
	add_child(editor.tool())
	auto_free(editor.tool())
	await editor.refresh()
	var hit := editor.pick(_on_deck(300.0) + Vector3(0.0, 30.0, 0.0), Vector3.DOWN)
	assert_bool(hit.has("select")).is_true()
	(hit["select"] as Callable).call()
	assert_str(editor.editing()).is_equal("bridge-b")
	var section: StructureInspectorSection = null
	for i in 10:
		await get_tree().process_frame
		section = editor.section()
		if section != null:
			break
	assert_object(section).is_not_null()
	assert_bool(shell.inspector_panel().content().is_ancestor_of(section)).is_true()
	assert_array(section.rows().map(func(row: Dictionary) -> String: return String(row["id"]))).is_equal(["bridge-b"])
	assert_str(editor.editing()).is_equal("bridge-b")
	assert_bool(editor.tool().is_editing()).is_true()
	assert_bool(section.edit_form().visible).is_true()
	assert_str(section.edit_form().structure_id()).is_equal("bridge-b")
	# the section edits the picked structure's design: Apply sends its set
	assert_str(String(section.get_meta(&"design", ""))).is_equal(DESIGN)
	editor.tool().cancel()
	Session.selection().clear()
	for i in 3:
		await get_tree().process_frame
	assert_str(editor.editing()).is_empty()
	get_window().size = window_size


## T-349: the layer of the Structures group hides the structures.
func test_the_structures_follow_their_layer() -> void:
	var meshes: StructureMeshes = auto_free(StructureMeshes.new())
	Session.layers().define(StructureMeshes.LAYER_ID, "Structures")
	Session.layers().set_visible(StructureMeshes.LAYER_ID, false)
	assert_bool(meshes.visible).is_false()
	Session.layers().set_visible(StructureMeshes.LAYER_ID, true)
	assert_bool(meshes.visible).is_true()
	Session.layers().undefine(StructureMeshes.LAYER_ID)
